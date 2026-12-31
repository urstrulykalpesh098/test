"""Free desk: the close-of-day scorecard, with no AI and no paid service.

Runs after the nightly backbone has refreshed the Cboe files. For every trading day it has not
handled yet, it:
  1. grades the open call set on the official Cboe closes,
  2. settles the daily paper book (S&P long all day, plus $100 paper bets on the range and band),
  3. writes the next session's three calls with the desk's own rules (method notes v2.9.8):
       - S&P closes up: 54% (base rate; no edge is claimed),
       - S&P 80% range: sigma = 0.96 x 20-day realised vol, storm rule, prob = the VIX formula's chance,
       - VIX 80% band: sigma = 20-day realised vol of VIX, prob = its own chance,
  4. records the trade's thesis and track record for God's Eye View's "Today" page.

Usage: python freedesk/desk.py --desk <desk branch checkout> --seed freedesk/seed
It only writes inside <desk>/analyses/output/freedesk/. Safe to run twice: a day already handled is skipped.
"""
import argparse
import math
import os
import shutil

from common import (OUT, load_series, next_session, now_utc, phi, read_json, rms,
                    short_day, write_json)

UP_PROB = 0.54
STAKE = 100.0


def series_dict(rows):
    return {d: v for d, v in rows}


def realised(rows_upto, n=20):
    closes = [v for _, v in rows_upto[-(n + 1):]]
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    return rms(rets)


def make_calls(made, spx_rows, vix_rows, vix3m):
    """The three calls for the session after `made`, from data up to and including `made`."""
    spx_upto = [r for r in spx_rows if r[0] <= made]
    vix_upto = [r for r in vix_rows if r[0] <= made]
    close, vix = spx_upto[-1][1], vix_upto[-1][1]
    for_d = next_session(made)
    iv = vix / 100.0 / math.sqrt(252)
    rv = 0.96 * realised(spx_upto)
    v3 = vix3m.get(made)
    storm = vix > 25 or (v3 is not None and v3 < vix)
    sig = max(rv, iv) if storm else rv
    lo = math.floor(close * math.exp(-1.28 * sig) / 5) * 5
    hi = math.ceil(close * math.exp(1.28 * sig) / 5) * 5
    p_range = phi(math.log(hi / close) / iv) - phi(math.log(lo / close) / iv)
    vs = realised(vix_upto)
    vlo = math.floor(vix * math.exp(-1.28 * vs) * 10) / 10
    vhi = math.ceil(vix * math.exp(1.28 * vs) * 10) / 10
    p_vix = phi(math.log(vhi / vix) / vs) - phi(math.log(vlo / vix) / vs) if vs > 0 else 0.8
    tag = short_day(for_d).split()[0].lower() + for_d[8:10].lstrip("0")
    day = short_day(for_d)
    prev = short_day(made)
    return {
        "made": made, "for": for_d, "close_ref": close, "vix_ref": vix,
        "method": {"iv_pct": round(iv * 100, 3), "rv_pct": round(rv * 100, 3), "storm": storm,
                   "vix_sigma_pct": round(vs * 100, 2)},
        "calls": [
            {"id": tag + "-up", "kind": "up", "prob": UP_PROB, "edge": False, "why": "none",
             "claim": f"S&P 500 closes up on {day} (above {prev}'s {close:,.2f})"},
            {"id": tag + "-range", "kind": "range", "prob": round(p_range, 3), "lo": lo, "hi": hi,
             "edge": False, "why": "none",
             "claim": f"S&P 500 {day} close lands inside {lo:,.0f}-{hi:,.0f} (80% range)"},
            {"id": tag + "-vix", "kind": "vix", "prob": round(p_vix, 3), "lo": vlo, "hi": vhi,
             "edge": False, "why": "none",
             "claim": f"VIX closes between {vlo:.1f} and {vhi:.1f} on {day} (80% band)"},
        ],
    }


def base_rate_text(spx_rows, upto):
    rows = [r for r in spx_rows if r[0] <= upto and r[0] >= "2016-11-28"]
    ups = sum(1 for i in range(1, len(rows)) if rows[i][1] > rows[i - 1][1])
    n = len(rows) - 1
    return ups, n


def settle(state, trades, d, close, vix):
    """Grade the open call set on day d's closes and settle the paper book."""
    op = state["open"]
    ref = op["close_ref"]
    r = close / ref - 1.0
    book = state["book"]
    pnl_side = book["equity"] * r  # always long: the up call sits at 54%
    bets = []
    for c in op["calls"]:
        if c["kind"] == "up":
            hit = close > ref
        elif c["kind"] == "range":
            hit = c["lo"] <= close <= c["hi"]
        else:
            hit = c["lo"] <= vix <= c["hi"]
        state["ledger"].append({
            "id": c["id"], "made": op["made"], "for": op["for"], "graded_on": d, "kind": c["kind"],
            "claim": c["claim"], "prob": c["prob"], "hit": bool(hit),
            "brier": round((c["prob"] - (1.0 if hit else 0.0)) ** 2, 4),
            "value": round(close if c["kind"] != "vix" else vix, 2), "source": "Cboe close",
        })
        if c["kind"] != "up":
            p = c["prob"]
            pnl = STAKE * (1 - p) / p if hit else -STAKE
            bets.append({"id": c["id"], "p": p, "hit": bool(hit), "pnl": round(pnl, 2)})
        else:
            book["days"] += 1
            book["up_hits"] += 1 if hit else 0
    bet_pnl = sum(b["pnl"] for b in bets)
    book["equity"] = round(book["equity"] + pnl_side + bet_pnl, 2)
    book["spy_hold"] = round(book["spy_hold"] * (1 + r), 2)
    book["bets"] += len(bets)
    book["bet_hits"] += sum(1 for b in bets if b["hit"])
    book["bet_pnl"] = round(book["bet_pnl"] + bet_pnl, 2)
    book["log"].append({"date": d, "side": "long", "from": ref, "to": close, "pnl_side": round(pnl_side, 2),
                        "bets": bets, "equity": book["equity"], "spy_hold": book["spy_hold"]})
    book["log"] = book["log"][-60:]

    # God's Eye View "Today": grade the open trade item and extend the curve.
    item = next((i for i in reversed(trades["items"]) if not i.get("result")), None)
    if item is not None:
        held = "yes" if close > ref else "no"
        for rs in item.get("reasons") or []:
            if rs.get("held") is None and rs.get("tag") == "base-rate":
                rs["held"] = held
        item["result"] = {
            "spy_pct": round(r * 100, 2), "pnl": round(pnl_side, 2), "value": book["equity"],
            "reason_held": held,
            "why": f"The S&P 500 {'rose' if r >= 0 else 'fell'} {abs(r) * 100:.2f}% to {close:,.2f} "
                   f"(Cboe close).",
            "lesson": "", "by": "free desk",
        }
    trades["curve"].append({"date": d, "book": book["equity"], "spy": book["spy_hold"]})
    trades["curve"] = trades["curve"][-260:]
    state["last_date"] = d


def open_trade_item(trades, cs, spx_rows):
    ups, n = base_rate_text(spx_rows, cs["made"])
    pct = ups / n * 100 if n else 54.0
    trades["items"].append({
        "date": cs["made"], "for": cs["for"], "call": "long", "prob": UP_PROB,
        "thesis": ("A base-rate call: the [S&P 500](term:sp500) closes up on about 54 days in 100, and the desk "
                   "has no tested reason to expect otherwise tonight, so the paper book stays [long](term:long). "
                   "Like a forecaster in a town that is sunny a bit more often than not: it says 'sunny' unless "
                   "it has a real reason not to."),
        "reasons": [{
            "text": f"In the Cboe S&P 500 history since 28 Nov 2016, the index closed up on {ups:,} of {n:,} "
                    f"days ({pct:.1f}%). That base rate is the whole reason for the call.",
            "tag": "base-rate", "source": "Cboe S&P 500 history (nightly copy in the Eye View repo)",
            "url": "https://github.com/urstrulykalpesh098/test/blob/claude/miro-fish-7vjyrd/analyses/data/history/CBOE_SPX.csv",
            "checked": cs["made"], "held": None}],
        "wrong_if": f"The S&P 500 closes below {cs['close_ref']:,.2f} on {short_day(cs['for'])}.",
        "result": None, "by": "free desk",
    })
    trades["items"] = trades["items"][-120:]


def scoreboard(state):
    led = state["ledger"]
    carry = state.get("carried", {})

    def block(rows):
        out = {"n": len(rows)}
        for k in ("up", "range", "vix"):
            rs = [x for x in rows if x["kind"] == k]
            out[k] = {"n": len(rs), "hits": sum(1 for x in rs if x["hit"]),
                      "brier": round(sum(x["brier"] for x in rs) / len(rs), 4) if rs else None}
        out["brier"] = round(sum(x["brier"] for x in rows) / len(rows), 4) if rows else None
        return out

    mine = [x for x in led if x.get("by") != "claude desk"]
    sets = sorted({x["for"] for x in led})
    last5 = [x for x in led if x["for"] in sets[-5:]]
    n_all = carry.get("graded", 0) + len(mine)
    b_all = None
    if n_all:
        b_all = round((carry.get("brier_all", 0) * carry.get("graded", 0) + sum(x["brier"] for x in mine)) / n_all, 4)
    return {"updated": now_utc(), "last_5_days": block(last5), "since_free_desk": block(mine),
            "all_time": {"graded": n_all, "brier": b_all,
                         "note": "Includes the Claude desk's graded calls up to 30 Dec 2026. 0.25 is a coin flip; lower is better."},
            "book": {k: state["book"][k] for k in ("equity", "spy_hold", "days", "up_hits", "bets", "bet_hits", "bet_pnl", "start", "start_date")}}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--desk", required=True)
    ap.add_argument("--seed", required=True)
    a = ap.parse_args(argv)
    out = os.path.join(a.desk, OUT)
    os.makedirs(out, exist_ok=True)
    for name in ("state.json", "trades.json", "story.json", "orchard.json"):
        if not os.path.exists(os.path.join(out, name)):
            shutil.copy(os.path.join(a.seed, name), os.path.join(out, name))
    state = read_json(os.path.join(out, "state.json"))
    trades = read_json(os.path.join(out, "trades.json"))

    spx = load_series(a.desk, "CBOE_SPX")
    vix = load_series(a.desk, "CBOE_VIX")
    v3 = series_dict(load_series(a.desk, "CBOE_VIX3M"))
    v9 = series_dict(load_series(a.desk, "CBOE_VIX9D"))
    vixd = series_dict(vix)
    days = [d for d, _ in spx if d > state["last_date"] and d in vixd]
    done = []
    for d in days:
        close = dict(spx)[d]
        settle(state, trades, d, close, vixd[d])
        cs = make_calls(d, spx, vix, v3)
        state["open"] = cs
        open_trade_item(trades, cs, spx)
        done.append(d)

    state["updated"] = now_utc()
    write_json(os.path.join(out, "state.json"), state)
    write_json(os.path.join(out, "trades.json"), trades | {"updated": now_utc()})
    write_json(os.path.join(out, "calls.json"), {k: state["open"][k] for k in ("made", "for", "calls", "close_ref", "vix_ref", "method")})
    write_json(os.path.join(out, "scoreboard.json"), scoreboard(state))
    write_json(os.path.join(out, "ledger.json"), state["ledger"][-400:])
    last = spx[-1][0]
    write_json(os.path.join(out, "today.json"), {
        "date": last, "spx": dict(spx)[last], "vix": vixd.get(last), "vix9d": v9.get(last),
        "source": "Cboe closes (nightly copy)", "at": now_utc()})
    print("free desk: handled", ", ".join(done) if done else "nothing new", "| open calls for", state["open"]["for"],
          "| book", state["book"]["equity"], "vs hold", state["book"]["spy_hold"])


if __name__ == "__main__":
    main()
