"""After a market shock, does the S&P lean one way over the next days? Tested on 1990-2022, held out 2023-26.

Rk (10 Dec 2026) wants a paper trading system that reacts to big events (like this week's Nvidia
fall). News is usually priced within minutes, so the edge, if any, is in how prices behave AFTER
the shock. This tests that at the market level, where 35 years of free daily data exist.

  Events (known at the close of day t): S&P down 2%+ or 3%+ in a day, a 5%+ slide over 5 days,
  VIX up 20%+ in a day, VIX closing above 30 for the first time in 20 days, S&P at a 1-year high
  (a calm control). Events of one type within 5 trading days of the last are merged (one shock).
  Reaction: S&P log return over the next 1, 5 and 20 sessions, minus the average for that horizon
  over the same years (excess). Train 1990-2022 fixes the sign; 2023-2026 is scored once.
  Overlay test: buy-and-hold, but for N days after each event either step aside (if training said
  the excess is negative) or hold double (if positive; paper only). Compared with plain holding.

    python analyses/studies/event_reaction.py -> analyses/output/review/event_reaction.json
Analysis only. Not investment advice. Stdlib only.
"""
import json, math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analyses.godseye.oracle import spx, load, asof  # noqa: E402

OUT = ROOT / "analyses" / "output" / "review" / "event_reaction.json"
HOLD = "2023-01-03"
HZ = [1, 5, 20]


def panel():
    S = spx()
    dates = [d for d in sorted(S) if d >= "1989-01-01"]
    px = [S[d] for d in dates]
    vix = asof(load("VIXCLS"), dates, max_stale=5)
    lr = [None] + [math.log(px[i] / px[i - 1]) for i in range(1, len(px))]
    return dates, px, vix, lr


def events(dates, px, vix, lr):
    ev = {k: [] for k in ("spx_down_2", "spx_down_3", "slide_5d_5", "vix_jump_20", "vix_cross_30", "spx_1y_high")}
    for i in range(260, len(dates)):
        if dates[i] < "1990-01-02":
            continue
        if lr[i] <= math.log(0.98):
            ev["spx_down_2"].append(i)
        if lr[i] <= math.log(0.97):
            ev["spx_down_3"].append(i)
        if math.log(px[i] / px[i - 5]) <= math.log(0.95):
            ev["slide_5d_5"].append(i)
        if vix[i] and vix[i - 1] and vix[i] / vix[i - 1] >= 1.2:
            ev["vix_jump_20"].append(i)
        if vix[i] and vix[i] > 30 and all(v is not None and v <= 30 for v in vix[i - 20:i]):
            ev["vix_cross_30"].append(i)
        if px[i] >= max(px[i - 252:i]):
            ev["spx_1y_high"].append(i)
    out = {}
    for k, idx in ev.items():
        keep, last = [], -99
        for i in idx:
            if i - last > 5:
                keep.append(i)
            last = i if i - last > 5 else last
        out[k] = keep
    return out


def fwd(lr, i, h):
    if i + h >= len(lr):
        return None
    return sum(lr[i + 1:i + h + 1])


def stats(xs):
    xs = [x for x in xs if x is not None]
    n = len(xs)
    if n < 3:
        return {"n": n}
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return {"n": n, "mean_pct": round(m * 100, 3), "t": round(m / (sd / math.sqrt(n)), 2) if sd else None,
            "up_share": round(sum(1 for x in xs if x > 0) / n, 3)}


def book(dates, lr, lo, hi, weight):
    """Daily paper book from lo..hi with exposure weight(i) for the return of day i."""
    eq, peak, mdd, rets = 1.0, 1.0, 0.0, []
    for i in range(lo, hi):
        g = weight(i) * (math.exp(lr[i]) - 1)
        rets.append(g)
        eq *= 1 + g
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    yrs = len(rets) / 252
    m = sum(rets) / len(rets)
    sd = math.sqrt(sum((x - m) ** 2 for x in rets) / (len(rets) - 1))
    return {"per_year": round(eq ** (1 / yrs) - 1, 4), "sharpe": round(m / sd * math.sqrt(252), 2), "max_drawdown": round(mdd, 4)}


def main():
    dates, px, vix, lr = panel()
    ev = events(dates, px, vix, lr)
    split = next(i for i, d in enumerate(dates) if d >= HOLD)
    start = next(i for i, d in enumerate(dates) if d >= "1990-01-02")
    res = {"what": __doc__.split("\n\n")[0], "train": [dates[start], dates[split - 1]], "holdout": [dates[split], dates[-1]],
           "events": {}, "buy_and_hold_holdout": book(dates, lr, split, len(lr), lambda i: 1.0)}
    for h in HZ:
        res.setdefault("unconditional", {})[h] = {
            "train": stats([fwd(lr, i, h) for i in range(start, split)])["mean_pct"],
            "holdout": stats([fwd(lr, i, h) for i in range(split, len(lr))])["mean_pct"]}
    passed = []
    for k, idx in ev.items():
        tr = [i for i in idx if i < split]
        ho = [i for i in idx if i >= split]
        row = {"n_train": len(tr), "n_holdout": len(ho), "holdout_dates": [dates[i] for i in ho][-12:], "by_horizon": {}}
        for h in HZ:
            ut, uh = res["unconditional"][h]["train"] / 100, res["unconditional"][h]["holdout"] / 100
            st = stats([None if fwd(lr, i, h) is None else fwd(lr, i, h) - ut for i in tr])
            sh = stats([None if fwd(lr, i, h) is None else fwd(lr, i, h) - uh for i in ho])
            sign = 1 if (st.get("mean_pct") or 0) > 0 else -1
            on = set()
            for i in tr + ho:
                on.update(range(i + 1, i + h + 1))
            w = (lambda i, on=on, sign=sign: (2.0 if sign > 0 else 0.0) if i in on else 1.0)
            ob = book(dates, lr, split, len(lr), w)
            bh = res["buy_and_hold_holdout"]
            strong = st.get("t") is not None and abs(st["t"]) >= 2
            same = sh.get("mean_pct") is not None and (sh["mean_pct"] > 0) == (sign > 0)
            beats = ob["sharpe"] > bh["sharpe"] and ob["per_year"] >= bh["per_year"]
            row["by_horizon"][h] = {"train_excess": st, "holdout_excess": sh,
                                    "overlay": "hold double" if sign > 0 else "step aside", "overlay_holdout": ob,
                                    "train_t_2plus": strong, "holdout_same_sign": same, "beats_holding_holdout": beats}
            if strong and same and beats:
                passed.append({"event": k, "days": h, "overlay": row["by_horizon"][h]["overlay"],
                               "train_excess_pct": st["mean_pct"], "train_t": st["t"], "holdout_excess_pct": sh["mean_pct"],
                               "n_holdout": sh["n"], "book": ob})
        res["events"][k] = row
    res["passed"] = passed
    res["verdict"] = (f"{len(passed)} event rules were strong in 1990-2022 (t of 2 or more), kept the same sign in 2023-26 "
                      f"and beat plain holding on both return and Sharpe in 2023-26." if passed else
                      "No event rule was strong in 1990-2022, kept its sign in 2023-26 and beat plain holding there.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))
    print(res["verdict"])
    print("buy&hold holdout", res["buy_and_hold_holdout"], "uncond", res["unconditional"])
    for k, row in res["events"].items():
        for h, v in row["by_horizon"].items():
            print(f"{k:13s} h{h:<2d} n {row['n_train']:4d}/{row['n_holdout']:3d} train {v['train_excess'].get('mean_pct')}% t {v['train_excess'].get('t')} "
                  f"| hold {v['holdout_excess'].get('mean_pct')}% up {v['holdout_excess'].get('up_share')} | {v['overlay']}: "
                  f"{v['overlay_holdout']['per_year']:.1%}/yr sh {v['overlay_holdout']['sharpe']} dd {v['overlay_holdout']['max_drawdown']:.1%}"
                  f"{'  PASS' if v['train_t_2plus'] and v['holdout_same_sign'] and v['beats_holding_holdout'] else ''}")


if __name__ == "__main__":
    main()
