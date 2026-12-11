"""Next week card: an 80% range for the S&P 500 five sessions ahead, and the odds of a 2%+ day.

Method (Rk approved 11 Dec 2026, "my version"):
  sigma_5 = k x VIX9D/100 x sqrt(5/252), with k = sqrt(mean(r5^2) / mean(sigma_raw^2)) fitted on
  every finished past week (expanding, so each test week only uses the past).  VIX9D prices
  next week's swings about 17% too big, so k is about 0.83.
  80% range = close x exp(+-1.2816 x sigma_5).
  P(at least one 2%+ day in 5) = 1 - (1 - 2 x Phi(-0.02 / daily sigma))^5.
If VIX9D is stale (more than 5 days behind the S&P), the 30-day VIX is used and the card says so.

Held-out record (computed here, every build): how often the range held, overall and after a 3%+
down week, 2014 on and 2019 on, plus the same for the page's old method (VIX-scaled past weeks).
Standard library only.
"""
import bisect, math
from datetime import date
from statistics import NormalDist

from analyses.godseye import oracle

H = 5
Z80 = 1.2816
N = NormalDist()


def series():
    sp = oracle.spx()
    v = oracle.load("CBOE_VIX")
    last = max(v) if v else "0000"
    v.update({d: x for d, x in oracle.load("VIXCLS").items() if d > last})
    return sp, oracle.load("CBOE_VIX9D"), v


def _p2(sd_daily):
    return 1 - (1 - 2 * N.cdf(-0.02 / sd_daily)) ** H


def walk(days, S, X, start="2012-01-01"):
    """Expanding-k walk. Yields (t, k, sigma5, r5) for each day whose 5-day outcome is known."""
    n = len(days)
    r5 = [math.log(S[i + H] / S[i]) if i + H < n else None for i in range(n)]
    sig = [X[i] / 100 * math.sqrt(H / 252) for i in range(n)]
    num = den = 0.0
    for t in range(n):
        j = t - H
        if j >= 0:
            num += r5[j] ** 2
            den += sig[j] ** 2
        if days[t] < start or den == 0:
            continue
        yield t, math.sqrt(num / den), sig[t], r5[t]


def record(days, S, X, frm):
    out = {"all": [0, 0], "drop": [0, 0], "p2": [0.0, 0, 0]}
    n = len(days)
    for t, k, s, r in walk(days, S, X):
        if r is None or days[t] < frm:
            continue
        s *= k
        held = -Z80 * s <= r <= Z80 * s
        out["all"][0] += held
        out["all"][1] += 1
        if t >= 5 and math.log(S[t] / S[t - 5]) <= -0.03:
            out["drop"][0] += held
            out["drop"][1] += 1
        out["p2"][0] += _p2(k * X[t] / 100 / math.sqrt(252))
        out["p2"][1] += any(abs(S[t + i + 1] / S[t + i] - 1) >= 0.02 for i in range(H))
        out["p2"][2] += 1
    f = lambda a: {"held": a[0], "n": a[1], "rate": round(a[0] / a[1], 3) if a[1] else None}
    return {"all": f(out["all"]), "after_drop": f(out["drop"]),
            "p2_said": round(out["p2"][0] / out["p2"][2], 3), "p2_happened": round(out["p2"][1] / out["p2"][2], 3)}


def old_method(days, S, V, frm):
    """The page's earlier way: past 5-day moves scaled by VIX then / VIX now, empirical 10th-90th."""
    n = len(days)
    pool, a, d = [], [0, 0], [0, 0]
    for t in range(n - H):
        j = t - H
        if j >= 0:
            bisect.insort(pool, math.log(S[j + H] / S[j]) / V[j])
        if days[t] < frm or len(pool) < 500:
            continue
        lo, hi = pool[int(.1 * len(pool))] * V[t], pool[int(.9 * len(pool))] * V[t]
        r = math.log(S[t + H] / S[t])
        h = lo <= r <= hi
        a[0] += h; a[1] += 1
        if t >= 5 and math.log(S[t] / S[t - 5]) <= -0.03:
            d[0] += h; d[1] += 1
    return {"all": round(a[0] / a[1], 3), "after_drop": round(d[0] / d[1], 3) if d[1] else None}


def build():
    sp, v9, vx = series()
    last_sp = max(sp)
    use9 = bool(v9) and (date.fromisoformat(last_sp) - date.fromisoformat(max(v9))).days <= 5
    X = v9 if use9 else vx
    days = sorted(set(sp) & set(X))
    S = [sp[d] for d in days]
    XX = [X[d] for d in days]
    k = None
    for _, k, _, _ in walk(days, S, XX):
        pass
    t = len(days) - 1
    px, xv = S[t], XX[t]
    s5 = k * xv / 100 * math.sqrt(H / 252)
    sd1 = k * xv / 100 / math.sqrt(252)
    drop_wk = round((S[t] / S[t - 5] - 1) * 100, 2)
    vd = sorted(set(sp) & set(vx))
    rec = {frm[:4]: record(days, S, XX, frm) for frm in ("2014-01-01", "2019-01-01")}
    old = {frm[:4]: old_method(vd, [sp[d] for d in vd], [vx[d] for d in vd], frm) for frm in ("2014-01-01", "2019-01-01")}
    return {
        "as_of": days[t], "spx": round(px, 2), "gauge": "VIX9D" if use9 else "VIX (VIX9D stale)",
        "gauge_value": round(xv, 2), "k": round(k, 3),
        "swing_pct": round(s5 * 100, 2), "day_pct": round(sd1 * 100, 2),
        "lo": round(px * math.exp(-Z80 * s5)), "hi": round(px * math.exp(Z80 * s5)),
        "lo_pct": round((math.exp(-Z80 * s5) - 1) * 100, 1), "hi_pct": round((math.exp(Z80 * s5) - 1) * 100, 1),
        "p2day": round(_p2(sd1), 3), "week_move_pct": drop_wk, "after_drop": drop_wk <= -3.0,
        "record": rec, "old_method": old,
        "method": "VIX9D shrunk to its own record (k), 80% range for 5 sessions; odds of at least one 2%+ day in 5.",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(build(), indent=1))
