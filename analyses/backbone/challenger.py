"""Sunday challenger (Rk 11 Dec 2026: "I want my system to evolve rather than just sit idly").

Every Sunday the nightly job pits a set of challenger ideas against the method the desk uses now
(the incumbent), on years the ideas were never tuned on (2019 on; anything fitted uses 2012-18).
A challenger "wins" only if it beats the incumbent on the held-out years AND on both halves of
them (2019-22 and 2023-on), so one lucky stretch can't carry it.  Winners become a yes/no
proposal for Rk.  Nothing is ever switched on here: rule changes stay behind Rk's yes.

Two contests:
  range  - next week's 80% S&P range. Score = interval score (width plus a penalty for misses;
           lower is better), plus how often it held.
  call   - the daily up/down paper trade (SPY long or short close to close). Score = yearly
           return and Sharpe vs the incumbent (always long, which is what the 54% base rate says).
Writes analyses/output/hub/challenger.json {built_utc, contests, history}. Standard library only.
"""
import json, math
from datetime import datetime, timezone
from pathlib import Path

from analyses.godseye import nextweek

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "analyses" / "output" / "hub" / "challenger.json"
Z = 1.2816
SPLITS = [("2019-01-01", "2022-12-31"), ("2023-01-01", "9999")]


def data():
    sp, v9, vx = nextweek.series()
    days = sorted(set(sp) & set(v9) & set(vx))
    return days, [sp[d] for d in days], [v9[d] for d in days], [vx[d] for d in days]


def fit_k(days, S, X, h=5, end="2018-12-31"):
    num = den = 0.0
    for i in range(len(days) - h):
        if days[i] > end:
            break
        num += math.log(S[i + h] / S[i]) ** 2
        den += (X[i] / 100) ** 2 * h / 252
    return math.sqrt(num / den)


# ---------------------------------------------------------------- range contest
def range_sigma(name, days, S, A, V):
    """Return sigma_5(t) for idea `name` (log-return units)."""
    n = len(days)
    rv5 = [None] * n
    for t in range(5, n):
        r = [math.log(S[i] / S[i - 1]) for i in range(t - 4, t + 1)]
        rv5[t] = math.sqrt(sum(x * x for x in r) / 5 * 252) * 100
    if name == "incumbent":              # VIX9D shrunk by k (the card)
        k = fit_k(days, S, A)
        return lambda t: k * A[t] / 100 * math.sqrt(5 / 252)
    if name == "vix30":
        k = fit_k(days, S, V)
        return lambda t: k * V[t] / 100 * math.sqrt(5 / 252)
    if name == "blend_rv":               # half VIX9D, half last week's realized swings
        B = [math.sqrt(A[t] * rv5[t]) if rv5[t] else A[t] for t in range(n)]
        k = fit_k(days, S, B)
        return lambda t: k * B[t] / 100 * math.sqrt(5 / 252)
    if name == "drop_widen":             # VIX9D, widened 15% after a 3%+ down week
        k = fit_k(days, S, A)
        return lambda t: k * A[t] / 100 * math.sqrt(5 / 252) * (1.15 if t >= 5 and S[t] / S[t - 5] <= 0.97 else 1)
    if name == "curve_tilt":             # VIX9D, scaled by how stressed the front of the curve is
        k = fit_k(days, S, A)
        return lambda t: k * A[t] / 100 * math.sqrt(5 / 252) * (A[t] / V[t]) ** 0.25
    raise KeyError(name)


RANGE_IDEAS = {
    "incumbent": "Today's card: 9-day VIX shrunk to its own record",
    "vix30": "Use the 30-day VIX instead of the 9-day one",
    "blend_rv": "Mix the 9-day VIX with last week's real swings",
    "drop_widen": "Widen the range 15% after a 3%+ down week",
    "curve_tilt": "Tilt by the 9-day VIX vs the 30-day VIX (front-end stress)",
}


def range_score(sig, days, S, frm, to):
    n = len(days)
    held = cnt = 0
    isc = 0.0
    for t in range(n - 5):
        if not (frm <= days[t] <= to):
            continue
        s = sig(t)
        r = math.log(S[t + 5] / S[t])
        lo, hi = -Z * s, Z * s
        held += lo <= r <= hi
        cnt += 1
        isc += (hi - lo) + 10 * max(0, lo - r) + 10 * max(0, r - hi)
    return {"n": cnt, "held": round(held / cnt, 3), "score": round(isc / cnt * 100, 3)}


def range_contest(days, S, A, V):
    res = {}
    for name, label in RANGE_IDEAS.items():
        sig = range_sigma(name, days, S, A, V)
        res[name] = {"label": label, "test": range_score(sig, days, S, "2019-01-01", "9999"),
                     "halves": [range_score(sig, days, S, a, b) for a, b in SPLITS]}
    inc = res["incumbent"]
    for name, r in res.items():
        if name == "incumbent":
            r["verdict"] = "incumbent"
            continue
        better = r["test"]["score"] < inc["test"]["score"] and all(
            h["score"] < ih["score"] for h, ih in zip(r["halves"], inc["halves"]))
        honest = abs(r["test"]["held"] - 0.80) <= 0.05
        r["gain_pct"] = round((inc["test"]["score"] - r["test"]["score"]) / inc["test"]["score"] * 100, 1)
        # a win must matter: at least 1% better, or it is a tie (noise), not a proposal
        r["verdict"] = "wins" if better and honest and r["gain_pct"] >= 1.0 else ("ties" if better and honest else "loses")
    return res


# ---------------------------------------------------------------- call contest
def call_rule(name, days, S, A, V):
    n = len(days)
    ma = lambda t, w: sum(S[t - w + 1:t + 1]) / w if t >= w - 1 else None
    if name == "incumbent":
        return lambda t: 1
    if name == "trend200":
        return lambda t: 1 if ma(t, 200) and S[t] > ma(t, 200) else -1
    if name == "fade_fear":             # short when the 9-day VIX sits far above the 30-day (panic), else long
        return lambda t: -1 if A[t] / V[t] > 1.15 else 1
    if name == "cash_in_storms":        # sit flat when VIX >= 30
        return lambda t: 0 if V[t] >= 30 else 1
    raise KeyError(name)


CALL_IDEAS = {
    "incumbent": "Always long (the 54% base rate says up)",
    "trend200": "Long above the 200-day average, short below",
    "fade_fear": "Short when the 9-day VIX is 15%+ above the 30-day, else long",
    "cash_in_storms": "Stand aside when VIX is 30 or more, else long",
}


def call_score(rule, days, S, frm, to):
    rets = []
    for t in range(len(days) - 1):
        if frm <= days[t] <= to:
            rets.append(rule(t) * (S[t + 1] / S[t] - 1))
    m = sum(rets) / len(rets)
    sd = math.sqrt(sum((x - m) ** 2 for x in rets) / len(rets))
    return {"n": len(rets), "yearly_pct": round(m * 252 * 100, 1), "sharpe": round(m / sd * math.sqrt(252), 2) if sd else None}


def call_contest(days, S, A, V):
    res = {}
    for name, label in CALL_IDEAS.items():
        rule = call_rule(name, days, S, A, V)
        res[name] = {"label": label, "test": call_score(rule, days, S, "2019-01-01", "9999"),
                     "halves": [call_score(rule, days, S, a, b) for a, b in SPLITS]}
    inc = res["incumbent"]
    for name, r in res.items():
        if name == "incumbent":
            r["verdict"] = "incumbent"
            continue
        better = r["test"]["sharpe"] > inc["test"]["sharpe"] and all(
            h["sharpe"] > ih["sharpe"] for h, ih in zip(r["halves"], inc["halves"]))
        r["verdict"] = "wins" if better and r["test"]["sharpe"] - inc["test"]["sharpe"] >= 0.1 else ("ties" if better else "loses")
    return res


def proposals(contests):
    out = []
    for c, res in contests.items():
        for name, r in res.items():
            if r["verdict"] == "wins":
                out.append({"contest": c, "idea": name, "label": r["label"],
                            "ask": f"Switch the {'next-week range' if c == 'range' else 'daily paper call'} to: {r['label']}?",
                            "evidence": r["test"]})
    return out


def run(path=OUT):
    days, S, A, V = data()
    contests = {"range": range_contest(days, S, A, V), "call": call_contest(days, S, A, V)}
    prev = {}
    try:
        prev = json.loads(Path(path).read_text())
    except Exception:
        pass
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    hist = (prev.get("history") or [])[-51:]
    hist.append({"at": now, "wins": [f"{p['contest']}:{p['idea']}" for p in proposals(contests)]})
    d = {"built_utc": now, "as_of": days[-1], "test_from": "2019-01-01", "contests": contests,
         "proposals": proposals(contests), "history": hist,
         "rule": "A challenger wins only by beating today's method on 2019-on AND on both 2019-22 and 2023-on, by a margin that matters (1%+ on the range score, 0.1+ on Sharpe); smaller is a tie. Winners go to Rk as a yes/no; nothing switches by itself."}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(d, separators=(",", ":")))
    return d


def summary(d):
    """Small part for the page db."""
    return {"built_utc": d["built_utc"], "proposals": d["proposals"],
            "contests": {c: {n: {"label": r["label"], "verdict": r["verdict"], "test": r["test"]} for n, r in res.items()}
                         for c, res in d["contests"].items()}}


if __name__ == "__main__":
    d = run()
    for c, res in d["contests"].items():
        print("==", c)
        for n, r in res.items():
            print(f"  {n:18s} {r['verdict']:9s} {r['test']}")
    print("proposals:", d["proposals"])
