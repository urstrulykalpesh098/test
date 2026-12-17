"""Storm check: how often VIX closed 30+ within 20 sessions after days that looked like today.

Context only. Analysis only. Not investment advice. Stdlib only.

Why (17 Dec 2026): a rival read said "VIX reached 30 in half of ~30 past cases" while the
oracle said about a third. Both can be true: the answer depends on which days count as
"like today". This module shows several honest cuts side by side, each with its sample size,
its 2019-on rate, and episodes counted once (a run of similar days within 20 sessions is one
episode), so the page can say how sure the number is instead of picking the scariest slice.
"""
import math

from analyses.godseye.oracle import spx, vix_series

H = 20


def _wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def _episodes(idx, gap=H):
    out, last = [], -10 ** 9
    for i in idx:
        if i - last >= gap:
            out.append(i)
            last = i
    return out


def cut(dates, V, idx, label, why):
    idx = [i for i in idx if i + H < len(V)]
    ep = _episodes(idx)
    hit = lambda i: 1 if max(V[i + 1:i + 1 + H]) >= 30 else 0
    k = sum(hit(i) for i in ep)
    rec = [i for i in ep if dates[i] >= "2019-01-01"]
    kr = sum(hit(i) for i in rec)
    return {"label": label, "why": why, "n": len(ep), "rate": round(k / len(ep), 3) if ep else None,
            "ci95": _wilson(k, len(ep)), "n_2019": len(rec),
            "rate_2019": round(kr / len(rec), 3) if rec else None}


def build(s=None, v=None):
    s = s if s is not None else spx()
    v = v if v is not None else vix_series()
    dates = sorted(set(s) & set(v))
    if len(dates) < 300:
        return {"error": "not enough history"}
    S = [s[d] for d in dates]
    V = [v[d] for d in dates]
    i0 = len(dates) - 1
    vx, ret = V[i0], S[i0] / S[i0 - 1] - 1
    # biggest one-day drop in the last 5 sessions sets the "after a shock" cut
    drops = [(S[j] / S[j - 1] - 1, j) for j in range(i0 - 4, i0 + 1)]
    worst, wj = min(drops)
    N = len(dates)
    cuts = [cut(dates, V, range(1, N), "Any day", "history's base rate, no matching at all")]
    lo, hi = vx - 2, vx + 2
    cuts.append(cut(dates, V, [i for i in range(1, N) if lo <= V[i] <= hi],
                    f"VIX between {lo:.0f} and {hi:.0f}", f"days when the fear gauge sat near today's {vx:.1f}"))
    if vx < 30:
        cuts.append(cut(dates, V, [i for i in range(1, N) if lo <= V[i] <= hi and S[i] / S[i - 1] - 1 <= -0.02],
                        f"VIX {lo:.0f}-{hi:.0f} on a 2%+ down day", "the scariest slice: fear near today's AND a big drop that day"))
    if worst <= -0.02:
        cuts.append(cut(dates, V, [i for i in range(6, N) if min(S[j] / S[j - 1] - 1 for j in range(i - 4, i + 1)) <= -0.02
                                   and lo <= V[i] <= hi],
                        f"VIX {lo:.0f}-{hi:.0f}, within a week of a 2%+ drop",
                        f"today's setup: the S&P fell {abs(worst) * 100:.1f}% on {dates[wj]}"))
    best = cuts[1] if cuts[1]["n"] >= 40 else cuts[0]
    narrow = [c for c in cuts if c["n"] and c["n"] < 40]
    return {"as_of": dates[-1], "vix": round(vx, 2), "day_pct": round(ret * 100, 2), "cuts": cuts,
            "headline": best["label"], "headline_rate": best["rate"],
            "note": ("Cuts with fewer than 40 episodes are shown but not trusted: their 95% range is wide."
                     if narrow else "Every cut has 40+ episodes."),
            "method": "Cboe VIX/SPX closes 1990 on (FRED after Cboe's last day). Hit = any VIX close of 30+ in the next 20 sessions. "
                      "Similar days within 20 sessions count once (episodes). 95% range is Wilson's."}


if __name__ == "__main__":
    import json
    print(json.dumps(build(), indent=1))
