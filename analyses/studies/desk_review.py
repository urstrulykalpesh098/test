"""Desk review, 10 Dec 2026: what went wrong and what worked, from the graded ledger.

Input: analyses/studies/ledger_2026-12-10.csv (every graded Desk Ledger prediction to 10 Dec
morning; probabilities and outcomes only). happened = 1 if the claim came true.

    python analyses/studies/desk_review.py  -> analyses/output/review/desk_review.json + readout

Analysis only. Not investment advice. Stdlib only.
"""
import csv, json, random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "analyses" / "studies" / "ledger_2026-12-10.csv"
OUT = ROOT / "analyses" / "output" / "review" / "desk_review.json"
V29 = "2026-11-27"   # first close-run call set written under desk v2.9 rules (formula-first)


def f(x):
    return None if x in ("", None) else float(x)


def load(path=SRC):
    rows = []
    with open(path) as fh:
        for r in csv.DictReader(fh):
            for k in ("prob", "prob_raw", "prob_adj", "prob_base", "prob_sim"):
                r[k] = f(r[k])
            r["happened"] = int(r["happened"])
            rows.append(r)
    return rows


def brier(rows, key="prob"):
    xs = [(r[key] - r["happened"]) ** 2 for r in rows if r.get(key) is not None]
    return (round(sum(xs) / len(xs), 4), len(xs)) if xs else (None, 0)


def boot_diff(rows, a, b, n=5000, seed=7):
    """Bootstrap the Brier gap a-b over calls that carry both (grouped by resolve day)."""
    rows = [r for r in rows if r.get(a) is not None and r.get(b) is not None]
    days = {}
    for r in rows:
        days.setdefault(r["resolves"], []).append(r)
    keys = list(days)
    if len(keys) < 3:
        return None
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        s = [r for k in (rnd.choice(keys) for _ in keys) for r in days[k]]
        out.append(sum((r[a] - r["happened"]) ** 2 - (r[b] - r["happened"]) ** 2 for r in s) / len(s))
    out.sort()
    return {"gap": round(sum((r[a] - r["happened"]) ** 2 - (r[b] - r["happened"]) ** 2 for r in rows) / len(rows), 4),
            "lo": round(out[int(.025 * n)], 4), "hi": round(out[int(.975 * n)], 4),
            "share_a_worse": round(sum(1 for x in out if x > 0) / n, 3), "n": len(rows), "days": len(keys)}


def calib(rows):
    bins = [(0, .3), (.3, .5), (.5, .7), (.7, .85), (.85, 1.01)]
    res = []
    for lo, hi in bins:
        s = [r for r in rows if lo <= r["prob"] < hi]
        if s:
            res.append({"bin": f"{int(lo*100)}-{min(100,int(hi*100))}%", "n": len(s),
                        "said": round(sum(r["prob"] for r in s) / len(s), 3),
                        "happened": round(sum(r["happened"] for r in s) / len(s), 3)})
    return res


def group(rows, key):
    g = {}
    for r in rows:
        g.setdefault(r[key], []).append(r)
    return {k: {"brier": brier(v)[0], "n": len(v), "hit_rate": round(sum(x["happened"] for x in v) / len(v), 3)}
            for k, v in sorted(g.items())}


def flips(rows):
    """Calls where the final prob landed on the other side of 50% from the desk's raw judgment."""
    out = []
    for r in rows:
        raw, fin = r["prob_raw"], r["prob"]
        if raw is None or abs(raw - .5) < 1e-9 or abs(fin - .5) < 1e-9:
            continue
        if (raw > .5) != (fin > .5):
            out.append({"id": r["id"], "raw": raw, "final": fin, "happened": r["happened"],
                        "raw_was_right": (raw > .5) == bool(r["happened"])})
    return out


def run():
    R = load()
    old = [r for r in R if r["made"] < V29]
    new = [r for r in R if r["made"] >= V29]
    close_new = [r for r in new if r["run"] == "close"]
    res = {
        "n": len(R), "brier_all": brier(R)[0], "coin": 0.25,
        "before_v29": {"brier": brier(old)[0], "n": len(old)},
        "since_v29": {"brier": brier(new)[0], "n": len(new)},
        "close_since_v29": {"brier": brier(close_new)[0], "n": len(close_new)},
        "by_run": group(R, "run"), "by_kind": group(R, "kind"),
        "by_kind_before": group(old, "kind"), "by_kind_since": group(new, "kind"),
        "calibration": calib(R), "calibration_before": calib(old),
        "forecasters_since_v29": {k: dict(zip(("brier", "n"), brier(close_new, k)))
                                  for k in ("prob", "prob_raw", "prob_adj", "prob_base", "prob_sim")},
        "range_final_vs_formula": boot_diff([r for r in close_new if r["kind"] == "range"], "prob", "prob_base"),
        "updown_base_vs_sim": boot_diff([r for r in close_new if r["kind"] == "updown"], "prob_base", "prob_sim"),
        "flips": flips(R),
        "ranges_before": {"held": sum(r["happened"] for r in old if r["kind"] == "range"),
                          "n": sum(1 for r in old if r["kind"] == "range")},
        "ranges_since": {"held": sum(r["happened"] for r in new if r["kind"] == "range"),
                         "n": sum(1 for r in new if r["kind"] == "range")},
        "vix_before": {"held": sum(r["happened"] for r in old if r["kind"] == "vix" and r["prob"] >= .7),
                       "n": sum(1 for r in old if r["kind"] == "vix" and r["prob"] >= .7)},
        "vix_since": {"held": sum(r["happened"] for r in new if r["kind"] == "vix" and r["prob"] >= .7),
                      "n": sum(1 for r in new if r["kind"] == "vix" and r["prob"] >= .7)},
        "updown_before": {"up_calls_over_50": sum(1 for r in old if r["kind"] == "updown" and r["prob"] > .5),
                          "came_true": sum(r["happened"] for r in old if r["kind"] == "updown" and r["prob"] > .5)},
    }
    # Replay: if every close-run range call since v2.9 had used the formula, what Brier?
    rng = [r for r in close_new if r["kind"] == "range"]
    res["replay_range_formula"] = {"desk": brier(rng)[0], "formula": brier(rng, "prob_base")[0], "n": len(rng)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    r = run()
    print(json.dumps({k: r[k] for k in ("n", "brier_all", "before_v29", "since_v29", "close_since_v29",
                                        "forecasters_since_v29", "range_final_vs_formula", "updown_base_vs_sim",
                                        "ranges_before", "ranges_since", "vix_before", "vix_since", "updown_before")}, indent=1))
    print("by_run", json.dumps(r["by_run"]))
    print("by_kind_before", json.dumps(r["by_kind_before"]))
    print("by_kind_since", json.dumps(r["by_kind_since"]))
    print("calibration_before", r["calibration_before"])
    print("flips", r["flips"])
