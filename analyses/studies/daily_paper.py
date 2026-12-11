"""Does any simple daily up/down call make money? A walk-forward paper test with a held-out stretch.

Rk (10 Dec 2026): "proof it makes money first, then learning". The desk's daily call set is
(1) S&P up or down tomorrow, (2) an 80% S&P range, (3) an 80% VIX band. Only (1) maps to a trade.
This study asks whether any simple, rule-based reading known at the close beats "up 54% of days"
for tomorrow's direction, and what a paper book that follows it would have earned.

  * Data: daily S&P closes (Cboe history spliced with FRED), VIX, 3-month VIX, 2010-2026.
  * Train 2010-2022: each signal's up-rate in each state is learned here only (shrunk toward
    the base rate with 50 pseudo-days). The signal is chosen on training Brier.
  * Holdout 2023-01-03 onward: never used for any choice. Scored once.
  * Paper book per signal: long the S&P at the close when the signal's P(up) is above the
    training base rate, flat otherwise; 1bp cost each time it switches. Compared with
    buy-and-hold (what "always up 54%" trades as). Paper only; no dividends; analysis only.

    python analyses/studies/daily_paper.py -> analyses/output/review/daily_paper.json
Not investment advice. Stdlib only.
"""
import json, math, random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analyses.godseye.oracle import spx, load, asof  # noqa: E402

OUT = ROOT / "analyses" / "output" / "review" / "daily_paper.json"
HOLD = "2023-01-03"
PRIOR = 50
COST = 0.0001


def panel():
    S = spx()
    dates = [d for d in sorted(S) if d >= "2009-01-01"]
    px = [S[d] for d in dates]
    vix = asof(load("VIXCLS"), dates, max_stale=5)
    vxv = asof(load("VXVCLS"), dates, max_stale=5)
    lr = [None] + [math.log(px[i] / px[i - 1]) for i in range(1, len(px))]
    rows = []
    for i in range(200, len(dates) - 1):
        if not vix[i] or lr[i] is None:
            continue
        rv = math.sqrt(sum(x * x for x in lr[i - 19:i + 1]) / 20)
        ma200 = sum(px[i - 199:i + 1]) / 200
        r5 = math.log(px[i] / px[i - 5])
        rows.append({"d": dates[i], "next": lr[i + 1], "up": 1 if lr[i + 1] > 0 else 0, "states": {
            "always": "all",
            "after_down_day": "down" if lr[i] < 0 else "up",
            "after_big_drop": "big drop" if lr[i] < -1.5 * rv else "other",
            "vix_curve": "inverted" if vxv[i] and vix[i] > vxv[i] else "normal",
            "trend_200d": "above" if px[i] > ma200 else "below",
            "vix_25": "high" if vix[i] > 25 else "low",
            "five_day_slide": "slid 2%+" if r5 < -0.02 else "other",
        }})
    return [r for r in rows if r["d"] >= "2010-01-01"]


SIGNALS = ["always", "after_down_day", "after_big_drop", "vix_curve", "trend_200d", "vix_25", "five_day_slide"]


def fit(train, sig):
    base = sum(r["up"] for r in train) / len(train)
    cnt = {}
    for r in train:
        s = r["states"][sig]
        n, u = cnt.get(s, (0, 0))
        cnt[s] = (n + 1, u + r["up"])
    return base, {s: {"n": n, "up_rate": round(u / n, 4), "p": (u + PRIOR * base) / (n + PRIOR)} for s, (n, u) in cnt.items()}


def brier(rows, probs):
    return sum((p - r["up"]) ** 2 for r, p in zip(rows, probs)) / len(rows)


def book(rows, probs, base):
    eq, peak, mdd, pos, rets, switches, days_in = 1.0, 1.0, 0.0, 0, [], 0, 0
    for r, p in zip(rows, probs):
        want = 1 if p >= base - 1e-9 else 0
        c = COST if want != pos else 0.0
        switches += want != pos
        pos = want
        g = pos * (math.exp(r["next"]) - 1) - c
        days_in += pos
        rets.append(g)
        eq *= 1 + g
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    yrs = len(rows) / 252
    m = sum(rets) / len(rets)
    sd = math.sqrt(sum((x - m) ** 2 for x in rets) / (len(rets) - 1)) or 1e-9
    return {"total_return": round(eq - 1, 4), "per_year": round(eq ** (1 / yrs) - 1, 4), "max_drawdown": round(mdd, 4),
            "sharpe": round(m / sd * math.sqrt(252), 2), "share_of_days_long": round(days_in / len(rows), 3),
            "switches": switches}


def boot_gap(rows, pa, pb, n=2000, block=21, seed=5):
    """Block bootstrap of Brier(b) - Brier(a) on the holdout; above 0 means a is better."""
    rnd = random.Random(seed)
    L = len(rows)
    d = [(pb[i] - rows[i]["up"]) ** 2 - (pa[i] - rows[i]["up"]) ** 2 for i in range(L)]
    out = []
    for _ in range(n):
        s, c = 0.0, 0
        while c < L:
            st = rnd.randrange(0, L - block)
            s += sum(d[st:st + block])
            c += block
        out.append(s / c)
    out.sort()
    return [round(out[int(.025 * n)], 5), round(out[int(.975 * n)], 5)]


def main():
    rows = panel()
    train = [r for r in rows if r["d"] < HOLD]
    hold = [r for r in rows if r["d"] >= HOLD]
    res = {"what": __doc__.split("\n\n")[0], "train": [train[0]["d"], train[-1]["d"], len(train)],
           "holdout": [hold[0]["d"], hold[-1]["d"], len(hold)], "signals": {}}
    base_tr = sum(r["up"] for r in train) / len(train)
    p_base_hold = [base_tr] * len(hold)
    for sig in SIGNALS:
        base, st = fit(train, sig)
        ptr = [st[r["states"][sig]]["p"] for r in train]
        ph = [st.get(r["states"][sig], {"p": base})["p"] for r in hold]
        res["signals"][sig] = {
            "states": {s: {"n_train": v["n"], "up_rate_train": v["up_rate"], "p": round(v["p"], 4),
                           "up_rate_holdout": round(sum(r["up"] for r in hold if r["states"][sig] == s) /
                                                    max(1, sum(1 for r in hold if r["states"][sig] == s)), 4),
                           "n_holdout": sum(1 for r in hold if r["states"][sig] == s)} for s, v in st.items()},
            "brier_train": round(brier(train, ptr), 5), "brier_holdout": round(brier(hold, ph), 5),
            "hit_holdout": round(sum(1 for r, p in zip(hold, ph) if (p >= 0.5) == (r["up"] == 1)) / len(hold), 4),
            "holdout_gap_vs_base_ci": boot_gap(hold, ph, p_base_hold) if sig != "always" else None,
            "book_train": book(train, ptr, base), "book_holdout": book(hold, ph, base),
        }
    tr_best = min((s for s in SIGNALS if s != "always"), key=lambda s: res["signals"][s]["brier_train"])
    res["chosen_on_train"] = tr_best
    res["base_rate_train"] = round(base_tr, 4)
    res["buy_and_hold_holdout"] = res["signals"]["always"]["book_holdout"]
    ch = res["signals"][tr_best]
    beat = ch["brier_holdout"] < res["signals"]["always"]["brier_holdout"]
    res["verdict"] = (f"Chosen on 2010-22: {tr_best}. Holdout Brier {ch['brier_holdout']} vs {res['signals']['always']['brier_holdout']} "
                      f"for 'always {base_tr:.0%} up' ({'better' if beat else 'not better'}; 95% interval of the gap "
                      f"{ch['holdout_gap_vs_base_ci']}, above 0 = better). Paper book {ch['book_holdout']['per_year']:.1%}/yr "
                      f"vs buy-and-hold {res['buy_and_hold_holdout']['per_year']:.1%}/yr; max drawdown "
                      f"{ch['book_holdout']['max_drawdown']:.1%} vs {res['buy_and_hold_holdout']['max_drawdown']:.1%}.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))
    print(res["verdict"])
    for s in SIGNALS:
        v = res["signals"][s]
        print(f"{s:15s} brier tr {v['brier_train']} ho {v['brier_holdout']} gapCI {v['holdout_gap_vs_base_ci']} "
              f"book ho {v['book_holdout']['per_year']:.1%}/yr sharpe {v['book_holdout']['sharpe']} mdd {v['book_holdout']['max_drawdown']:.1%} "
              f"long {v['book_holdout']['share_of_days_long']:.0%} | train {v['book_train']['per_year']:.1%}/yr sharpe {v['book_train']['sharpe']}")
        print("     ", {k: (x["up_rate_train"], x["up_rate_holdout"], x["n_holdout"]) for k, x in v["states"].items()})


if __name__ == "__main__":
    main()
