"""Replay the desk's daily call set over 2011-2026, and a power simulation for the skill meter.

Two questions the 153 graded calls cannot answer on their own:
  1. RANGE CALLS. The close run writes an 80% S&P range with rule 5 v5 widths, then states a
     probability. Since 27 Nov the stated prob (blend, ~0.81-0.85) lost to the VIX formula's
     prob for the same band (0.85-0.96) on 7 of 7 days. Is that luck of a calm fortnight, or
     does the formula's prob beat a flat 0.80 over 16 years? And is another width better?
  2. SKILL METER. How many graded days does it take before a real edge shows up?

    python analyses/studies/callset_replay.py -> analyses/output/review/callset_replay.json

Analysis only. Not investment advice. Stdlib only.
"""
import json, math, random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analyses.godseye.oracle import spx, load, asof  # noqa: E402

OUT = ROOT / "analyses" / "output" / "review" / "callset_replay.json"
Z = 1.2816


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def replay():
    S = spx()
    dates = [d for d in sorted(S) if d >= "2010-01-01"]
    px = [S[d] for d in dates]
    vix = asof(load("VIXCLS"), dates, max_stale=5)
    vxv = asof(load("VXVCLS"), dates, max_stale=5)
    lr = [None] + [math.log(px[i] / px[i - 1]) for i in range(1, len(px))]
    recs = []
    for i in range(21, len(dates) - 1):
        if not vix[i]:
            continue
        rv = math.sqrt(sum(x * x for x in lr[i - 19:i + 1]) / 20)
        iv = vix[i] / 100 / math.sqrt(252)
        storm = vix[i] > 25 or (vxv[i] is not None and vxv[i] < vix[i])
        s_rule = max(0.96 * rv, iv) if storm else 0.96 * rv
        nxt = lr[i + 1]
        rec = {"d": dates[i + 1], "y": nxt, "up": 1 if nxt > 0 else 0, "iv": iv, "rule": s_rule,
               "hyb": math.sqrt(0.96 * rv * iv) if not storm else max(math.sqrt(0.96 * rv * iv), iv)}
        recs.append(rec)
    return recs


def band_stats(recs, key):
    inside = [1 if abs(r["y"]) <= Z * r[key] else 0 for r in recs]
    # Winkler interval score for an 80% band (lower is better): width + 10 x miss distance
    ws = []
    for r in recs:
        w = 2 * Z * r[key]
        miss = max(0.0, abs(r["y"]) - Z * r[key])
        ws.append((w + 2 / 0.2 * miss) * 100)
    # probability statements for the rule-5 band: flat 0.80 vs the VIX formula's P(inside) for that band
    return {"held": round(sum(inside) / len(inside), 4), "n": len(inside),
            "width_pct": round(sum(2 * Z * r[key] for r in recs) / len(recs) * 100, 3),
            "interval_score": round(sum(ws) / len(ws), 4)}


def prob_statements(recs):
    """For the rule-5 band, which stated probability scores best: flat 0.80, the VIX formula, or
    the half-and-half blend the desk effectively used?"""
    out = {}
    for name in ("flat80", "formula", "half"):
        b = 0.0
        for r in recs:
            inside = 1 if abs(r["y"]) <= Z * r["rule"] else 0
            pf = 2 * ncdf(Z * r["rule"] / r["iv"]) - 1
            p = 0.8 if name == "flat80" else (pf if name == "formula" else 0.5 * (0.8 + pf))
            b += (p - inside) ** 2
        out[name] = round(b / len(recs), 4)
    # by era, to see if the answer flips
    eras = {}
    for r in recs:
        e = "2010-14" if r["d"] < "2015" else "2015-19" if r["d"] < "2020" else "2020-22" if r["d"] < "2023" else "2023-26"
        eras.setdefault(e, []).append(r)
    out["by_era"] = {}
    for e, rs in sorted(eras.items()):
        row = {}
        for name in ("flat80", "formula"):
            b = 0.0
            for r in rs:
                inside = 1 if abs(r["y"]) <= Z * r["rule"] else 0
                pf = 2 * ncdf(Z * r["rule"] / r["iv"]) - 1
                p = 0.8 if name == "flat80" else pf
                b += (p - inside) ** 2
            row[name] = round(b / len(rs), 4)
        row["held"] = round(sum(1 for r in rs if abs(r["y"]) <= Z * r["rule"]) / len(rs), 3)
        row["n"] = len(rs)
        out["by_era"][e] = row
    # When the formula says the rule band is very safe (formula P >= 0.9), how often did it hold?
    hi = [r for r in recs if 2 * ncdf(Z * r["rule"] / r["iv"]) - 1 >= 0.9]
    out["when_formula_90plus"] = {"n": len(hi), "held": round(sum(1 for r in hi if abs(r["y"]) <= Z * r["rule"]) / max(1, len(hi)), 3),
                                  "formula_said": round(sum(2 * ncdf(Z * r["rule"] / r["iv"]) - 1 for r in hi) / max(1, len(hi)), 3)}
    return out


def updown(recs):
    n = len(recs)
    up = sum(r["up"] for r in recs) / n
    return {"up_rate": round(up, 4), "n": n, "brier_054": round(sum((0.54 - r["up"]) ** 2 for r in recs) / n, 4),
            "brier_050": 0.25}


def power(seed=5, sims=1500):
    """Monte Carlo: a desk whose daily set of 3 calls truly beats its baselines by `edge` Brier.
    How many trading days until the day-bootstrap 95% range clears zero (4 times in 5)?
    Noise per call-day is taken from the ledger's own spread of Brier gaps (sd ~0.10 per day)."""
    rnd = random.Random(seed)
    sd_day = 0.10
    res = []
    for edge in (0.005, 0.01, 0.02, 0.04):
        need = None
        for days in (20, 40, 60, 100, 150, 250, 400, 600, 1000, 1500):
            ok = 0
            trials = 300
            for _ in range(trials):
                xs = [rnd.gauss(edge, sd_day) for _ in range(days)]
                m = sum(xs) / days
                se = math.sqrt(sum((x - m) ** 2 for x in xs) / (days - 1) / days)
                if m - 1.96 * se > 0:
                    ok += 1
            if ok / trials >= 0.8:
                need = days
                break
        res.append({"edge": edge, "days_needed": need, "years": round(need / 252, 1) if need else None})
    return {"sd_per_day": sd_day, "rows": res}


def main():
    R = replay()
    out = {
        "period": [R[0]["d"], R[-1]["d"]],
        "updown": updown(R),
        "bands": {"rule5_v5": band_stats(R, "rule"), "vix_formula": band_stats(R, "iv"), "hybrid": band_stats(R, "hyb")},
        "bands_since_2023": {k: band_stats([r for r in R if r["d"] >= "2023"], v)
                             for k, v in (("rule5_v5", "rule"), ("vix_formula", "iv"), ("hybrid", "hyb"))},
        "prob_for_rule5_band": prob_statements(R),
        "power": power(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
