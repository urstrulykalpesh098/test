"""The desk's bench: parts that are not earning their place are benched, never deleted, and re-checked weekly.

Rk (10 Dec 2026): "the things which are not useful get trimmed, but it should think ahead because
sometimes the thing which are not working can be useful in few weeks few months... be smart before
deleting it", as a weekly cycle.

Every Sunday (and on `nightly.py --research`) this re-runs each benched part's own test on data it
never trained on, records the result, and marks what changed since last week:
  * money-map links: return to the main map automatically once they warn ahead again in the held-out
    check (godseye.py computes it each build); nothing about the desk's calls depends on them.
  * daily up/down signals and market-shock rules: re-tested with the 2023-on holdout. Passing makes
    one a CANDIDATE that waits for Rk; it never changes a desk or book rule on its own.
  * oracle forecasts shown as history's rate (5% drop, direction): a candidate once the weekly
    backtest shows skill whose 95% interval clears zero.
  * parts benched by decision (Monday Guess, lab analysts, suspended rules, retired lessons): listed
    with what it would take to bring them back.
Output: analyses/output/hub/bench.json {built_utc, items[], changes[], history[]}. Stdlib only.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "analyses" / "output" / "hub" / "bench.json"

DECIDED = [
    {"id": "monday_guess", "kind": "desk part", "name": "Monday Guess (Sunday forecast for Monday)",
     "why": "Benched by Rk 10 Dec 2026: Brier 0.356 on 18 calls, worse than a coin flip.",
     "return_if": "Needs Rk: a Sunday view would have to beat 'up 54%' on 20+ new weekend calls in a shadow test."},
    {"id": "lab_analysts", "kind": "desk part", "name": "Seven one-feature lab analysts",
     "why": "Archived 26 Nov 2026: none beat the up-rate over 1,951 days.",
     "return_if": "nightly.py --with-analysts re-runs them; return if one beats the base rate on new data."},
    {"id": "trend_day_shrink", "kind": "rule", "name": "Trend-day shrink (rule 4)",
     "why": "Suspended 26 Nov 2026: its edge came from labelling calls with hindsight.",
     "return_if": "The Sunday review may propose it again if it wins on prior-day labels over 20+ days."},
    {"id": "lessons_L2_L4", "kind": "lesson", "name": "Lessons L2, L3, L4",
     "why": "Retired 29 Nov 2026 (under 50% after 8 uses, or replaced by rules 2 and 5).",
     "return_if": "A new miss autopsy candidate with chance under 0.05 that repeats on new calls."},
]


def _load(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return None


def items_now():
    items = []
    g = _load(ROOT / "analyses" / "output" / "godseye" / "godseye.json") or {}
    names = {n["id"]: n["label"] for n in g.get("nodes", [])}
    for e in g.get("edges", []):
        lc = e.get("lead_check") or {}
        active = e.get("kind") == "tested" and lc.get("warns")
        items.append({"id": f"link:{e['id']}", "kind": "map link", "name": f"{names.get(e['a'], e['a'])} to {names.get(e['b'], e['b'])}",
                      "status": "active" if active else "bench",
                      "test": (f"warns ahead: before 2023 r {lc.get('train_r')}, 2023-on r {lc.get('holdout_r')} (needs 0.20 then 0.15, same sign)"
                               if e.get("kind") == "tested" else "theory only: no data test possible yet"),
                      "return_if": "Returns to the main map by itself when it warns ahead in the held-out check."})
    try:
        from analyses.studies import daily_paper, event_reaction
        daily_paper.main()
        event_reaction.main()
    except Exception as ex:
        print("bench: studies skipped:", ex)
    dp = _load(ROOT / "analyses" / "output" / "review" / "daily_paper.json") or {}
    bh = (dp.get("buy_and_hold_holdout") or {})
    for sig, v in (dp.get("signals") or {}).items():
        if sig == "always":
            continue
        ci = v.get("holdout_gap_vs_base_ci") or [0, 0]
        b = v.get("book_holdout") or {}
        ok = ci[0] > 0 and b.get("per_year", -1) >= bh.get("per_year", 0) and b.get("sharpe", -9) > bh.get("sharpe", 0)
        items.append({"id": f"signal:{sig}", "kind": "daily signal", "name": f"Daily up/down signal: {sig.replace('_', ' ')}",
                      "status": "candidate (awaiting Rk)" if ok else "bench",
                      "test": f"2023-on: Brier gap vs 'up 54%' {ci}; paper {b.get('per_year', 0):.1%}/yr vs holding {bh.get('per_year', 0):.1%}",
                      "return_if": "Brier gap interval above zero AND the paper book beats holding on return and Sharpe, then Rk decides."})
    er = _load(ROOT / "analyses" / "output" / "review" / "event_reaction.json") or {}
    passed = {(p["event"], str(p["days"])) for p in er.get("passed", [])}
    for ev, row in (er.get("events") or {}).items():
        for h, v in row["by_horizon"].items():
            ok = (ev, str(h)) in passed
            items.append({"id": f"shock:{ev}:{h}", "kind": "shock rule", "name": f"After {ev.replace('_', ' ')}: {v['overlay']} for {h} days",
                          "status": "candidate (awaiting Rk)" if ok else "bench",
                          "test": f"train excess {v['train_excess'].get('mean_pct')}% (t {v['train_excess'].get('t')}); "
                                  f"2023-on {v['holdout_excess'].get('mean_pct')}% on {v['holdout_excess'].get('n')} events; "
                                  f"book {v['overlay_holdout']['per_year']:.1%}/yr",
                          "return_if": "t of 2+ before 2023, same sign after, and beats holding on return and Sharpe, then Rk decides."})
    o = _load(ROOT / "analyses" / "output" / "hub" / "oracle.json") or {}
    for key, label in (("dd5", "5% drop odds from the model"), ("up", "Direction from the model")):
        t = ((o.get("backtest") or {}).get("targets") or {}).get(key) or {}
        ci = t.get("gap_vs_base_ci") or [0, 0]
        ok = ci and ci[0] > 0 and (t.get("skill_vs_base_test") or 0) > 0.02
        items.append({"id": f"oracle:{key}", "kind": "forecast", "name": label,
                      "status": "candidate (awaiting Rk)" if ok else "bench",
                      "test": f"2019-26 skill vs history's rate {t.get('skill_vs_base_test')}, 95% interval {ci}",
                      "return_if": "Skill above 2% with the interval clear of zero in the weekly backtest; until then the page shows history's rate."})
    for d in DECIDED:
        items.append(d | {"status": "bench", "test": "benched by decision"})
    return items


def run(path=OUT):
    prev = _load(path) or {"items": [], "history": []}
    old = {i["id"]: i["status"] for i in prev.get("items", [])}
    items = items_now()
    changes = [{"id": i["id"], "name": i["name"], "from": old.get(i["id"]), "to": i["status"]}
               for i in items if old.get(i["id"]) and old[i["id"]] != i["status"]]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    hist = prev.get("history", []) + [{"at": now, "bench": sum(i["status"] == "bench" for i in items),
                                       "active": sum(i["status"] == "active" for i in items),
                                       "candidates": [i["id"] for i in items if i["status"].startswith("candidate")],
                                       "changes": changes}]
    doc = {"built_utc": now, "what": "Benched, never deleted; re-checked weekly on data each part never trained on.",
           "items": items, "changes": changes, "history": hist[-26:]}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, indent=1))
    print(f"bench: {hist[-1]['bench']} benched, {hist[-1]['active']} active, candidates {hist[-1]['candidates']}, {len(changes)} changes")
    return doc


def summary(doc):
    """Small part for the page db (godseye/latest)."""
    return {"built_utc": doc["built_utc"], "changes": doc["changes"],
            "items": [{k: i[k] for k in ("id", "kind", "name", "status", "test", "return_if") if k in i} for i in doc["items"]]}


if __name__ == "__main__":
    run()
