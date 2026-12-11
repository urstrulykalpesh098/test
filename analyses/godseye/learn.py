"""God's Eye View: the page keeps score of itself and writes a lesson every evening.

Called from oracle.build() each night (GitHub nightly job, no AI involved):
  1. log    - adds tonight's forecast to analyses/output/hub/oracle_log.json (one entry per data day).
  2. grade  - forecasts made 20 trading days ago now have an answer; each is graded.
  3. record - the page's own hit rates: range held, swing forecasts within 25%, drop and VIX-30 odds
              against history's plain rate. Replayed weeks (the same model, data as it stood then,
              from the walk-forward backtest) are kept apart from live forecasts.
  4. lesson - the newest graded forecast in plain words: what went wrong, and ONE proposed rule
              change from the last 26 graded forecasts. Proposals wait for Rk; nothing here changes
              a rule or a number on its own.
  5. labels - the real hit rate to print next to every confidence number on the page.
  6. changes - what moved since the previous day's forecast.
Stdlib only. Analysis only, not advice.
"""
import json
import math
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "analyses" / "output" / "hub" / "oracle_log.json"
WINDOW = 26          # graded forecasts used for a proposal
SEED_WEEKS = 52      # replayed weeks used to start the record


def _d(s):
    return date.fromisoformat(s).strftime("%-d %b %Y")


def _grade_from_row(r):
    t = r.get("t")
    if not t:
        return None
    return {"dd5": int(t["dd5"]), "vix30": int(t["vix30"]), "up": int(t["up"]), "rv": round(t["rv"], 1),
            "ret": round((math.exp(t["ret"]) - 1) * 100, 1)}


def seed(bt):
    out = []
    for s in (bt or {}).get("series", [])[-SEED_WEEKS:]:
        if "q10" not in s:
            continue
        out.append({"d": s["d"], "src": "replay", "vix": s["vix"], "dd5": s["p"], "b5": s["pb"],
                    "vix30": s["p30"], "b30": s.get("pb30"), "rv": s["rv"], "lo": s["q10"], "hi": s["q90"],
                    "graded": {"dd5": s["y"], "vix30": s["y30"], "rv": s["rvy"], "ret": s["ret"]}})
    return out


def entry_from(doc):
    w = doc["weather"]
    return {"d": doc["as_of"], "src": "live", "spx": w["spx"], "vix": w["vix"], "dd5": w["dd5"], "b5": w["base"]["dd5"],
            "vix30": w["vix30"], "b30": w["base"]["vix30"], "rv": w["rv"], "lo": w["q10"], "hi": w["q90"], "graded": None}


def judge(e):
    """Plain-words verdict on one graded forecast. Returns (went_wrong list, held list)."""
    g, wrong, ok = e["graded"], [], []
    ratio = g["rv"] / e["rv"] if e["rv"] else 1
    if ratio > 1.25:
        wrong.append(f"We expected the S&P to swing about {e['rv']:.0f} (yearly volatility); it swung {g['rv']:.0f}, "
                     f"{ratio:.1f} times as much.")
    elif ratio < 0.8:
        wrong.append(f"We expected swings of about {e['rv']:.0f}; it was calmer, {g['rv']:.0f}.")
    else:
        ok.append(f"Swing forecast {e['rv']:.0f} vs actual {g['rv']:.0f}: within 25%.")
    if e["lo"] <= g["ret"] <= e["hi"]:
        ok.append(f"The S&P ended {g['ret']:+.1f}%, inside the 80% range ({e['lo']:+.1f}% to {e['hi']:+.1f}%).")
    else:
        wrong.append(f"The S&P ended {g['ret']:+.1f}%, outside the 80% range ({e['lo']:+.1f}% to {e['hi']:+.1f}%).")
    if g["dd5"] and e["dd5"] < 0.25:
        wrong.append(f"A 5% drop happened; we had given it only {e['dd5']:.0%}.")
    elif not g["dd5"] and e["dd5"] > 0.4:
        wrong.append(f"We gave a 5% drop {e['dd5']:.0%}; it did not happen.")
    if g["vix30"] and e["vix30"] < 0.25:
        wrong.append(f"VIX hit 30; we had given that only {e['vix30']:.0%}.")
    elif not g["vix30"] and e["vix30"] > 0.4:
        wrong.append(f"We gave VIX 30+ {e['vix30']:.0%}; it did not happen.")
    return wrong, ok


def brier(es, key, pkey, bkey):
    xs = [(e[pkey], e.get(bkey), e["graded"][key]) for e in es if e.get(bkey) is not None]
    if not xs:
        return None, None
    m = sum((p - y) ** 2 for p, _, y in xs) / len(xs)
    b = sum((q - y) ** 2 for _, q, y in xs) / len(xs)
    return round(m, 4), round(b, 4)


def record(es):
    if not es:
        return {"n": 0}
    held = sum(1 for e in es if e["lo"] <= e["graded"]["ret"] <= e["hi"])
    within = sum(1 for e in es if e["rv"] and abs(e["graded"]["rv"] / e["rv"] - 1) <= .25)
    ratios = sorted(e["graded"]["rv"] / e["rv"] for e in es if e["rv"])
    m5, b5 = brier(es, "dd5", "dd5", "b5")
    m30, b30 = brier(es, "vix30", "vix30", "b30")
    return {"n": len(es), "from": es[0]["d"], "to": es[-1]["d"],
            "range_held": round(held / len(es), 3), "range_held_n": held,
            "rv_within25": round(within / len(es), 3), "rv_within25_n": within,
            "rv_median_ratio": round(ratios[len(ratios) // 2], 2) if ratios else None,
            "drops": sum(e["graded"]["dd5"] for e in es), "drop_said": round(sum(e["dd5"] for e in es) / len(es), 3),
            "vix30s": sum(e["graded"]["vix30"] for e in es), "vix30_said": round(sum(e["vix30"] for e in es) / len(es), 3),
            "dd5_score": m5, "dd5_score_history": b5, "vix30_score": m30, "vix30_score_history": b30}


def propose(es):
    """ONE proposed rule change from the last WINDOW graded forecasts, or a plain 'no change'."""
    w = es[-WINDOW:]
    if len(w) < 10:
        return {"rule": None, "why": f"Only {len(w)} graded forecasts so far; a rule needs at least 10.", "status": "none"}
    r = record(w)
    # Only act on a miss bigger than luck: the hold count must sit 2 standard errors from 80%.
    # (Weekly forecasts overlap, so even this is generous; the cap keeps any one change small.)
    off = r["range_held_n"] - .8 * r["n"]
    if abs(off) > 2 * math.sqrt(r["n"] * .16):
        # how much wider/narrower the range needed to be to hold 8 of 10
        need = sorted(abs(e["graded"]["ret"]) / (e["hi"] if e["graded"]["ret"] >= 0 else -e["lo"]) for e in w
                      if (e["hi"] if e["graded"]["ret"] >= 0 else -e["lo"]) > 0)
        f = min(1.15, max(0.85, need[int(.8 * (len(need) - 1))]))
        verb = "Widen" if f > 1 else "Narrow"
        return {"rule": f"{verb} the 80% range by {abs(f - 1):.0%} until it holds about 8 times in 10 again.",
                "why": f"Over the last {r['n']} graded forecasts the range held {r['range_held_n']} times "
                       f"({r['range_held']:.0%}); an honest 80% range should hold about {round(.8 * r['n'])}.",
                "status": "awaiting Rk"}
    if r["rv_median_ratio"] and (r["rv_median_ratio"] > 1.2 or r["rv_median_ratio"] < .83):
        up = r["rv_median_ratio"] > 1
        return {"rule": f"{'Raise' if up else 'Lower'} the swing forecast by {abs(r['rv_median_ratio'] - 1):.0%} "
                        f"while recent swings keep running {'above' if up else 'below'} it.",
                "why": f"In the last {r['n']} graded forecasts the actual swing was typically {r['rv_median_ratio']:.2f} "
                       f"times the forecast; only {r['rv_within25_n']} landed within 25%.",
                "status": "awaiting Rk"}
    for key, label in (("dd5", "a 5% drop"), ("vix30", "VIX at 30+")):
        m, b = r[f"{key}_score"], r[f"{key}_score_history"]
        if m is not None and b is not None and m > b * 1.1:
            return {"rule": f"Show history's plain rate for {label} instead of the model's number until the model "
                            f"beats it again over 26 forecasts.",
                    "why": f"Over the last {r['n']} graded forecasts the model's odds for {label} scored {m:.3f} "
                           f"against {b:.3f} for history's plain rate (lower is better).",
                    "status": "awaiting Rk"}
    return {"rule": None,
            "why": f"No change proposed. Over the last {r['n']} graded forecasts the range held {r['range_held']:.0%} "
                   f"and {r['rv_within25']:.0%} of swing forecasts landed within 25%: within normal luck.",
            "status": "none"}


def labels(doc):
    """Real hit rates to print next to each confidence number."""
    bt, w = doc.get("backtest") or {}, doc["weather"]

    def bin_for(rel, x):
        for b in rel or []:
            if b["lo"] <= x < b["hi"]:
                return {"said": b["said"], "happened": b["happened"], "n": b["n"]}
        return None
    return {"dd5": bin_for(bt.get("dd5_reliability_test"), w["dd5"]),
            "vix30": bin_for(bt.get("vix30_reliability_test"), w["vix30"]),
            "range": (bt.get("cover80_test") or {}).get("vix"),
            "rv_within25": bt.get("rv_within25_test"), "rv_within25_vix": bt.get("rv_within25_test_vix"),
            "period": f"{bt.get('split', '2019')[:4]}-{(bt.get('to') or '')[:4]}", "n": None}


def changes(live):
    if len(live) < 2:
        return None
    a, b = live[-2], live[-1]
    items = [("S&P 500", a.get("spx"), b.get("spx"), "{:,.0f}"), ("VIX", a["vix"], b["vix"], "{:.1f}"),
             ("Chance of a 5% drop", a["dd5"], b["dd5"], "{:.0%}"), ("Chance VIX hits 30", a["vix30"], b["vix30"], "{:.0%}"),
             ("Expected swing", a["rv"], b["rv"], "{:.1f}"),
             ("80% range low", a["lo"], b["lo"], "{:+.1f}%"), ("80% range high", a["hi"], b["hi"], "{:+.1f}%")]
    return {"from": a["d"], "to": b["d"],
            "items": [{"label": l, "before": f.format(x) if x is not None else "-", "after": f.format(y) if y is not None else "-",
                       "up": None if x is None or y is None else (y > x if y != x else None)} for l, x, y, f in items]}


def update(doc, rows, path=LOG):
    try:
        log = json.loads(Path(path).read_text())
    except Exception:
        log = {"entries": [], "lessons": []}
    es = log["entries"]
    if not es:
        es.extend(seed(doc.get("backtest")))
    # 1. log tonight's forecast (one per data day)
    e = entry_from(doc)
    es[:] = [x for x in es if not (x["src"] == "live" and x["d"] == e["d"])] + [e]
    es.sort(key=lambda x: (x["d"], x["src"]))
    # 2. grade
    idx = {r["d"]: r for r in rows}
    fresh = []
    for x in es:
        if x["graded"] is None and x["d"] in idx:
            g = _grade_from_row(idx[x["d"]])
            if g:
                x["graded"] = g
                fresh.append(x)
    graded = [x for x in es if x["graded"]]
    live = [x for x in es if x["src"] == "live"]
    # 4. lesson for the newest graded forecast (one per data day)
    newest = (fresh or graded[-1:])
    lessons = log.get("lessons", [])
    if newest:
        x = newest[-1]
        wrong, ok = judge(x)
        lesson = {"written": doc["as_of"], "about": x["d"], "src": x["src"], "went_wrong": wrong, "held": ok,
                  "proposal": propose(graded)}
        lessons = [l for l in lessons if l["written"] != lesson["written"]] + [lesson]
    log = {"entries": es[-400:], "lessons": lessons[-60:]}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(log, separators=(",", ":")))
    return {
        "record": {"replay": record([x for x in graded if x["src"] == "replay"]),
                   "live": record([x for x in graded if x["src"] == "live"]),
                   "live_pending": sum(1 for x in live if not x["graded"])},
        "recent": [{k: x[k] for k in ("d", "src", "rv", "lo", "hi", "dd5", "vix30")} | {"graded": x["graded"]}
                   for x in graded[-8:]],
        "lessons": lessons[-10:],
        "labels": labels(doc),
        "changes": changes(live),
    }
