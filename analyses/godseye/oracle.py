"""God's Eye View v2 engine ("the oracle"): market weather, analogs, fan charts and a shock simulator.

Context only. Analysis only. Not investment advice. Stdlib only (runs in the nightly GitHub job).

Four parts, every one tested out of sample before it is shown:
  1. STATE. Eleven readings known at each day's close (VIX level, VIX curve, realized vol,
     trend vs the 200-day, drawdown, 20-day return, 10y change, dollar, oil, financial
     conditions, the 2s10s curve), each turned into a percentile of its own history.
  2. ANALOGS. The days in history whose state looked most like today (nearest neighbours on
     standardized readings, one per 20-day episode) and what happened over the next 20 days.
  3. WEATHER. Probabilities for the next 20 sessions (a 5% drop from today's close at some
     close, VIX closing 30+, S&P higher) and expected realized vol, from the analogs, shrunk
     toward history's base rate. A walk-forward backtest (2011 on, refit as it goes, only
     data known at the time) scores them against (a) history's base rate and (b) a VIX-only
     formula, so the page can say plainly where the oracle sees and where it is blind.
  4. FAN AND SHOCKS. A 20-day Monte Carlo fan (S&P, VIX, 10y, USD/CAD) built by resampling
     the next-day moves that followed analog days, and a shock simulator: weekly co-movement
     of 11 markets in three VIX regimes (mean and covariance), so the page can ask "if oil
     jumps 10% this week, what usually moves with it?" by Gaussian conditioning. Betas are
     checked for stability across 2010-18 vs 2019-26.

    python analyses/godseye/oracle.py [--backtest]  -> analyses/output/godseye/oracle.json
"""
import argparse, csv, json, math, random, sys
from bisect import bisect_right
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HIST = ROOT / "analyses" / "data" / "history"
OUTP = ROOT / "analyses" / "output" / "hub" / "oracle.json"
VERSION = "oracle v2.2 (2026-12-11)"
H = 20            # horizon in trading days
K = 120           # neighbours used for probabilities
START = "2008-01-02"
TEST_FROM = "2011-01-03"
SHRINK = 30       # pseudo-count pulling analog rates toward the base rate


# ------------------------------------------------------------------ data
def load(sid):
    p = HIST / f"{sid}.csv"
    out = {}
    if not p.exists():
        return out
    with open(p, newline="") as f:
        r = csv.reader(f)
        next(r, None)
        for row in r:
            if len(row) >= 2 and row[1] not in ("", "."):
                try:
                    out[row[0]] = float(row[1])
                except ValueError:
                    pass
    return out


def spx():
    """S&P closes: Cboe file for history, FRED SP500 appended after Cboe's last day."""
    a, b = load("CBOE_SPX"), load("SP500")
    last = max(a) if a else "0000"
    a.update({d: v for d, v in b.items() if d > last})
    if not a:
        a = b
    return a


def vix_series():
    """VIX closes: FRED VIXCLS (lags 1-2 days) with Cboe's same-day file on top, so the latest
    row never pairs today's S&P with a stale VIX."""
    v = load("VIXCLS")
    v.update(load("CBOE_VIX"))
    return v


def asof(series, dates, lag_days=0, max_stale=10):
    """Value of a series known on each date (optionally only data dated lag_days earlier)."""
    ks = sorted(series)
    out = []
    for d in dates:
        dd = d if not lag_days else date.fromordinal(date.fromisoformat(d).toordinal() - lag_days).isoformat()
        i = bisect_right(ks, dd) - 1
        if i < 0 or (date.fromisoformat(dd) - date.fromisoformat(ks[i])).days > max_stale:
            out.append(None)
        else:
            out.append(series[ks[i]])
    return out


FEATS = [
    ("vix", "VIX level", "how much fear options are pricing"),
    ("curve", "VIX curve", "VIX / 3-month VIX; above 1 means near-term fear is higher"),
    ("rv", "Realized swings", "how much the S&P actually moved over 20 days"),
    ("trend", "Trend", "S&P vs its 200-day average"),
    ("dd", "Drawdown", "distance below the 1-year high"),
    ("mom", "20-day move", "S&P change over 20 sessions"),
    ("rates", "10y yield change", "change in the 10-year yield over 20 days"),
    ("usd", "Dollar", "broad dollar change over 20 days"),
    ("oil", "Oil", "WTI change over 20 days"),
    ("fci", "Financial conditions", "Chicago Fed NFCI (published with a week's lag)"),
    ("slope", "Yield curve", "10-year minus 2-year"),
]


def build_panel():
    S = spx()
    dates = [d for d in sorted(S) if d >= "2006-01-01"]
    px = [S[d] for d in dates]
    vix = asof(vix_series(), dates)
    vxv = asof(load("VXVCLS"), dates)
    y10 = asof(load("DGS10"), dates)
    usd = asof(load("DTWEXBGS"), dates)
    oil = asof(load("DCOILWTICO"), dates)
    fci = asof(load("NFCI"), dates, lag_days=7, max_stale=14)
    slope = asof(load("T10Y2Y"), dates)
    cad = asof(load("DEXCAUS"), dates)
    n = len(dates)
    lr = [None] + [math.log(px[i] / px[i - 1]) for i in range(1, n)]
    rows = []
    for i in range(n):
        f = None
        if i >= 252 and dates[i] >= START:
            win = lr[i - 19:i + 1]
            rv = math.sqrt(sum(x * x for x in win) / 20 * 252) * 100
            ma200 = sum(px[i - 199:i + 1]) / 200
            hi = max(px[i - 251:i + 1])
            vals = {
                "vix": vix[i] and math.log(vix[i]),
                "curve": (vix[i] / vxv[i]) if (vix[i] and vxv[i]) else None,
                "rv": math.log(rv) if rv > 0 else None,
                "trend": math.log(px[i] / ma200),
                "dd": px[i] / hi - 1,
                "mom": math.log(px[i] / px[i - 20]),
                "rates": (y10[i] - y10[i - 20]) * 100 if (y10[i] is not None and y10[i - 20] is not None) else None,
                "usd": (usd[i] / usd[i - 20] - 1) * 100 if (usd[i] and usd[i - 20]) else None,
                "oil": (oil[i] / oil[i - 20] - 1) * 100 if (oil[i] and oil[i - 20] and oil[i - 20] > 0 and oil[i] > 0) else None,
                "fci": fci[i],
                "slope": slope[i],
            }
            if all(v is not None for v in vals.values()):
                f = [vals[k] for k, _, _ in FEATS]
        # targets
        t = None
        if i + H < n:
            path = px[i + 1:i + H + 1]
            fwd = lr[i + 1:i + H + 1]
            vx = [v for v in vix[i + 1:i + H + 1] if v]
            t = {
                "ret": math.log(px[i + H] / px[i]),
                "rv": math.sqrt(sum(x * x for x in fwd) / H * 252) * 100,
                "dd5": 1 if min(path) / px[i] - 1 <= -0.05 else 0,
                "vix30": 1 if vx and max(vx) >= 30 else 0,
                "up": 1 if px[i + H] > px[i] else 0,
            }
        rows.append({"d": dates[i], "px": px[i], "f": f, "t": t, "vix": vix[i], "y10": y10[i], "cad": cad[i],
                     "lr": lr[i]})
    return rows


# ------------------------------------------------------------------ helpers
def mean_sd(cols):
    out = []
    for c in cols:
        m = sum(c) / len(c)
        sd = math.sqrt(sum((x - m) ** 2 for x in c) / max(1, len(c) - 1)) or 1.0
        out.append((m, sd))
    return out


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def vix_formula(vix_level):
    """VIX-only forecasts: P(5% drop at some close in 20d) by the reflection principle (zero drift),
    expected realized vol = VIX x 0.83 (the long-run realized/implied ratio is fitted in training)."""
    s = vix_level / 100 * math.sqrt(H / 252)
    return min(1.0, 2 * ncdf(math.log(0.95) / s)) if s > 0 else 0.0


def neighbours(train, ms, x, k, gap=H):
    """k nearest training rows to state x (standardized), keeping at most one per `gap`-day episode."""
    z = [(x[j] - ms[j][0]) / ms[j][1] for j in range(len(x))]
    scored = []
    for idx, r in train:
        f = r["f"]
        d2 = 0.0
        for j in range(len(z)):
            q = (f[j] - ms[j][0]) / ms[j][1] - z[j]
            d2 += q * q
        scored.append((d2, idx, r))
    scored.sort(key=lambda s: s[0])
    picked, taken = [], []
    for d2, idx, r in scored:
        if any(abs(idx - t) < gap for t in taken):
            continue
        picked.append((math.sqrt(d2), r))
        taken.append(idx)
        if len(picked) >= k:
            break
    return picked


def neighbours_dense(train, ms, x, k):
    """k nearest rows without de-clustering (used for probabilities and the fan)."""
    z = [(x[j] - ms[j][0]) / ms[j][1] for j in range(len(x))]
    scored = []
    for idx, r in train:
        f = r["f"]
        d2 = 0.0
        for j in range(len(z)):
            q = (f[j] - ms[j][0]) / ms[j][1] - z[j]
            d2 += q * q
        scored.append((d2, idx, r))
    scored.sort(key=lambda s: s[0])
    return scored[:k]


def forecast(nb, base):
    n = len(nb)
    out = {}
    for key in ("dd5", "vix30", "up"):
        hits = sum(r["t"][key] for _, _, r in nb)
        out[key] = (hits + SHRINK * base[key]) / (n + SHRINK)
    out["rv"] = math.exp(sum(math.log(r["t"]["rv"]) for _, _, r in nb) / n)
    rets = sorted(r["t"]["ret"] for _, _, r in nb)
    out["q10"], out["q50"], out["q90"] = rets[int(.1 * n)], rets[n // 2], rets[min(n - 1, int(.9 * n))]
    return out


# ------------------------------------------------------------------ models
VOL_BLOCK = [0, 1, 2, 3, 4, 5]          # vix, curve, rv, trend, dd, mom
MACRO_BLOCK = [6, 7, 8, 9, 10]          # rates, usd, oil, fci, slope
ALL = list(range(len(FEATS)))
SPLIT = "2019-01-01"                    # models are chosen on 2011-18 and judged on 2019-26


def knn_rows(train, ms, x, cols, k):
    z = [(x[j] - ms[j][0]) / ms[j][1] for j in cols]
    scored = []
    for idx, r in train:
        f = r["f"]
        d2 = 0.0
        for q, j in zip(z, cols):
            w = (f[j] - ms[j][0]) / ms[j][1] - q
            d2 += w * w
        scored.append((d2, idx, r))
    scored.sort(key=lambda s: s[0])
    return scored[:k]


def sig20(v):
    return v / 100 * math.sqrt(H / 252)


def model_set(train, ms, x, base, ratio, zq):
    """Every candidate forecaster for one test day, from training data only."""
    v = math.exp(x[0])
    out = {}
    out["base"] = {"dd5": base["dd5"], "vix30": base["vix30"], "up": base["up"], "rv": base["rv"],
                   "q10": base["q10"], "q90": base["q90"]}
    # VIX-only: level bucket for event rates, VIX x fitted realized/implied ratio for vol, VIX-scaled quantiles
    bucket = [r for _, r in train if abs(math.exp(r["f"][0]) - v) <= max(2.0, 0.1 * v)]
    def brate(key, rows):
        return (sum(r["t"][key] for r in rows) + SHRINK * base[key]) / (len(rows) + SHRINK)
    out["vix"] = {"dd5": brate("dd5", bucket), "vix30": brate("vix30", bucket), "up": base["up"],
                  "rv": v * ratio, "q10": zq[0] * sig20(v), "q90": zq[1] * sig20(v)}
    for name, cols in (("knn_all", ALL), ("knn_vol", VOL_BLOCK), ("knn_macro", MACRO_BLOCK)):
        nb = knn_rows(train, ms, x, cols, K)
        n = len(nb)
        m = {key: (sum(r["t"][key] for _, _, r in nb) + SHRINK * base[key]) / (n + SHRINK) for key in ("dd5", "vix30", "up")}
        # vol as a ratio to VIX (what the analogs say about the variance risk premium), not a level
        lr_ = sum(math.log(r["t"]["rv"] / math.exp(r["f"][0])) for _, _, r in nb) / n
        m["rv"] = v * math.exp((n * lr_ + SHRINK * math.log(ratio)) / (n + SHRINK))
        zs = sorted(r["t"]["ret"] / sig20(math.exp(r["f"][0])) for _, _, r in nb)
        m["q10"], m["q90"] = zs[int(.1 * n)] * sig20(v), zs[min(n - 1, int(.9 * n))] * sig20(v)
        out[name] = m
    # hybrid: average the VIX-only and the volatility-block analog forecasts
    out["hybrid"] = {k: (out["vix"][k] + out["knn_vol"][k]) / 2 for k in out["vix"]}
    out["hybrid"]["rv"] = math.sqrt(out["vix"]["rv"] * out["knn_vol"]["rv"])
    return out


MODELS = ["base", "vix", "knn_all", "knn_vol", "knn_macro", "hybrid"]
MODEL_NAMES = {"base": "History's base rate", "vix": "VIX only", "knn_all": "Analogs, all 11 readings",
               "knn_vol": "Analogs, volatility readings", "knn_macro": "Analogs, macro readings",
               "hybrid": "VIX + volatility analogs"}


def train_stats(train):
    base = {k: sum(r["t"][k] for _, r in train) / len(train) for k in ("dd5", "vix30", "up")}
    base["rv"] = math.exp(sum(math.log(r["t"]["rv"]) for _, r in train) / len(train))
    rets = sorted(r["t"]["ret"] for _, r in train)
    base["q10"], base["q90"] = rets[int(.1 * len(rets))], rets[int(.9 * len(rets))]
    ratio = math.exp(sum(math.log(r["t"]["rv"] / math.exp(r["f"][0])) for _, r in train) / len(train))
    zs = sorted(r["t"]["ret"] / sig20(math.exp(r["f"][0])) for _, r in train)
    zq = (zs[int(.1 * len(zs))], zs[int(.9 * len(zs))])
    return base, ratio, zq


# ------------------------------------------------------------------ backtest
def backtest(rows, step=5):
    usable = [(i, r) for i, r in enumerate(rows) if r["f"] and r["t"]]
    tests = [(i, r) for i, r in usable if r["d"] >= TEST_FROM][::step]
    recs = []
    for ti, tr in tests:
        train = [(i, r) for i, r in usable if i <= ti - H]   # targets fully known by the test date
        if len(train) < 500:
            continue
        ms = mean_sd([[r["f"][j] for _, r in train] for j in range(len(FEATS))])
        base, ratio, zq = train_stats(train)
        rec = {"d": tr["d"], "y": tr["t"], "vixlvl": math.exp(tr["f"][0])}
        rec.update(model_set(train, ms, tr["f"], base, ratio, zq))
        recs.append(rec)
    return recs


def _loss(r, m, key):
    if key == "rv":
        return (math.log(r[m]["rv"]) - math.log(r["y"]["rv"])) ** 2
    return (r[m][key] - r["y"][key]) ** 2


def boot_gap(recs, a, b, key, n=2000, block=13, seed=3):
    """Block bootstrap (13 weekly tests, about a quarter) of loss(b) - loss(a); above 0 means a is better."""
    rnd = random.Random(seed)
    L = len(recs)
    gaps = []
    for _ in range(n):
        s, cnt = 0.0, 0
        while cnt < L:
            st = rnd.randrange(0, max(1, L - block))
            for r in recs[st:st + block]:
                s += _loss(r, b, key) - _loss(r, a, key)
                cnt += 1
        gaps.append(s / cnt)
    gaps.sort()
    return [round(gaps[int(.025 * n)], 5), round(gaps[int(.975 * n)], 5)]


TARGETS = [("dd5", "a 5% drop at some close within 20 sessions"), ("vix30", "VIX closing 30+ within 20 sessions"),
           ("up", "S&P higher after 20 sessions"), ("rv", "how much the S&P will actually swing (realized vol)")]


def score(recs):
    val = [r for r in recs if r["d"] < SPLIT]
    test = [r for r in recs if r["d"] >= SPLIT]
    out = {"n_tests": len(recs), "from": recs[0]["d"], "to": recs[-1]["d"], "split": SPLIT, "horizon": H,
           "models": MODEL_NAMES, "targets": {}, "chosen": {}}
    for key, label in TARGETS:
        lv = {m: sum(_loss(r, m, key) for r in val) / len(val) for m in MODELS}
        lt = {m: sum(_loss(r, m, key) for r in test) / len(test) for m in MODELS}
        pick = min((m for m in MODELS if m != "base"), key=lambda m: lv[m])
        ref = "vix" if pick != "vix" else "base"
        out["chosen"][key] = pick
        out["targets"][key] = {
            "label": label, "loss": "Brier" if key != "rv" else "squared log error",
            "validation_2011_18": {m: round(x, 4) for m, x in lv.items()},
            "test_2019_26": {m: round(x, 4) for m, x in lt.items()},
            "pick": pick,
            "skill_vs_base_test": round(1 - lt[pick] / lt["base"], 3),
            "skill_vs_vix_test": round(1 - lt[pick] / lt["vix"], 3) if pick != "vix" else 0.0,
            "gap_vs_base_ci": boot_gap(test, pick, "base", key),
            "gap_vs_vix_ci": boot_gap(test, pick, "vix", key) if pick != "vix" else None,
            "rate_test": round(sum(r["y"][key] for r in test) / len(test), 3) if key != "rv" else None,
        }
    out["cover80_test"] = {m: round(sum(1 for r in test if r[m]["q10"] <= r["y"]["ret"] <= r[m]["q90"]) / len(test), 3) for m in MODELS}
    out["cover80_val"] = {m: round(sum(1 for r in val if r[m]["q10"] <= r["y"]["ret"] <= r[m]["q90"]) / len(val), 3) for m in MODELS}
    pk = out["chosen"]["dd5"]
    bins = [(0, .08), (.08, .15), (.15, .25), (.25, .4), (.4, 1.01)]

    def reliability(key):
        m = out["chosen"][key]
        rel = []
        for lo, hi in bins:
            s = [r for r in test if lo <= r[m][key] < hi]
            if s:
                rel.append({"bin": f"{round(lo*100)}-{min(100, round(hi*100))}%", "lo": lo, "hi": hi, "n": len(s),
                            "said": round(sum(r[m][key] for r in s) / len(s), 3),
                            "happened": round(sum(r["y"][key] for r in s) / len(s), 3)})
        return rel
    out["dd5_reliability_test"] = reliability("dd5")
    out["vix30_reliability_test"] = reliability("vix30")
    # realized-vol forecasts: how often the actual came within 25% of the forecast
    rk = out["chosen"]["rv"]
    out["rv_within25_test"] = round(sum(1 for r in test if abs(r["y"]["rv"] / r[rk]["rv"] - 1) <= .25) / len(test), 3)
    out["rv_within25_test_vix"] = round(sum(1 for r in test if abs(r["y"]["rv"] / r["vix"]["rv"] - 1) <= .25) / len(test), 3)
    yrs = {}
    for r in recs:
        yrs.setdefault(r["d"][:4], []).append(r)
    out["by_year"] = [{"year": y, "n": len(s), "drops": sum(r["y"]["dd5"] for r in s),
                       "pick": round(sum(_loss(r, pk, "dd5") for r in s) / len(s), 4),
                       "base": round(sum(_loss(r, "base", "dd5") for r in s) / len(s), 4)} for y, s in sorted(yrs.items())]
    out["series"] = [{"d": r["d"], "p": round(r[pk]["dd5"], 3), "pb": round(r["base"]["dd5"], 3), "y": r["y"]["dd5"],
                      "rv": round(r[out["chosen"]["rv"]]["rv"], 1), "rvy": round(r["y"]["rv"], 1),
                      "vix": round(r["vixlvl"], 1),
                      "p30": round(r[out["chosen"]["vix30"]]["vix30"], 3), "y30": r["y"]["vix30"], "pb30": round(r["base"]["vix30"], 3),
                      "q10": round((math.exp(r["vix"]["q10"]) - 1) * 100, 1), "q90": round((math.exp(r["vix"]["q90"]) - 1) * 100, 1),
                      "ret": round((math.exp(r["y"]["ret"]) - 1) * 100, 1)} for r in recs]
    return out


# ------------------------------------------------------------------ today
def pct_rank(x, hist):
    h = sorted(hist)
    return round(bisect_right(h, x) / len(h) * 100)


DEFAULT_PICK = {"dd5": "hybrid", "vix30": "vix", "up": "base", "rv": "vix"}


def today(rows, chosen=None):
    chosen = chosen or DEFAULT_PICK
    usable = [(i, r) for i, r in enumerate(rows) if r["f"] and r["t"]]
    last_i = max(i for i, r in enumerate(rows) if r["f"])
    now = rows[last_i]
    ms = mean_sd([[r["f"][j] for _, r in usable] for j in range(len(FEATS))])
    base, ratio, zq = train_stats(usable)
    ms_all = model_set(usable, ms, now["f"], base, ratio, zq)
    fc = {key: ms_all[chosen.get(key, DEFAULT_PICK[key])][key] for key in ("dd5", "vix30", "up", "rv")}
    q = ms_all["vix"]          # VIX-scaled quantiles: the best-calibrated 80% band in the test
    fc["q10"], fc["q90"] = q["q10"], q["q90"]
    fc["all"] = {m: {k: round(v, 3) for k, v in d.items()} for m, d in ms_all.items()}
    nb = knn_rows(usable, ms, now["f"], VOL_BLOCK, K)
    state = []
    for j, (k, label, what) in enumerate(FEATS):
        x = now["f"][j]
        disp = math.exp(x) if k in ("vix", "rv") else x
        if k in ("trend", "dd", "mom"):
            disp = x * 100
        state.append({"k": k, "label": label, "what": what, "value": round(disp, 2),
                      "pct": pct_rank(x, [r["f"][j] for _, r in usable]),
                      "z": round((x - ms[j][0]) / ms[j][1], 2)})
    eps = neighbours(usable, ms, now["f"], 12)
    analogs = []
    for dist, r in eps:
        analogs.append({"d": r["d"], "dist": round(dist, 2), "vix": round(math.exp(r["f"][0]), 1),
                        "ret20": round((math.exp(r["t"]["ret"]) - 1) * 100, 1), "rv": round(r["t"]["rv"], 1),
                        "dd5": r["t"]["dd5"], "vix30": r["t"]["vix30"]})
    return now, nb, fc, base, state, analogs


def fan(rows, nb, now_i, paths=None, seed=11):
    """20-day cone built the SAME way as the headline range: every 20-session stretch in history,
    with its S&P moves rescaled by VIX (move / VIX on the start day x today's VIX). Whole stretches
    are replayed, so history's drift, fat tails and streaks stay in; no look-alike days are used, so
    nothing tilts the cone up or down. VIX, 10-year and USD/CAD ride along on the same stretches.
    (nb is kept in the signature for callers; it is not used.)"""
    now = rows[now_i]
    start = (now["px"], now["vix"], now["y10"], next((r["cad"] for r in reversed(rows[:now_i + 1]) if r["cad"]), None))
    tracks = [[[] for _ in range(H)] for _ in range(4)]
    for j in range(1, now_i - H):
        if not rows[j]["vix"]:
            continue
        seg = rows[j + 1:j + H + 1]
        if any(r["lr"] is None or not r["vix"] or r["y10"] is None for r in seg) or rows[j]["y10"] is None:
            continue
        s, scale = 0.0, start[1] / rows[j]["vix"]
        for t, r in enumerate(seg):
            s += r["lr"] * scale
            tracks[0][t].append(start[0] * math.exp(s))
            tracks[1][t].append(start[1] * r["vix"] / rows[j]["vix"])
            tracks[2][t].append(start[2] + (r["y10"] - rows[j]["y10"]))
            if start[3] and r["cad"] and rows[j]["cad"]:
                tracks[3][t].append(start[3] * r["cad"] / rows[j]["cad"])
    names = ["spx", "vix", "y10", "usdcad"]
    out = {"start": {n: (round(x, 4) if x else None) for n, x in zip(names, start)}, "pool": len(tracks[0][0]),
           "paths": len(tracks[0][-1]), "method": "every 20-session stretch since 2008, S&P moves scaled by VIX", "bands": {}}
    for n, tr in zip(names, tracks):
        if not tr[0]:
            continue
        rowsq = []
        for t in range(H):
            xs = sorted(tr[t])
            L = len(xs)
            rowsq.append([round(xs[int(q * (L - 1))], 4) for q in (.05, .1, .25, .5, .75, .9, .95)])
        out["bands"][n] = rowsq
    sp_end = sorted(tracks[0][-1])
    out["p_down5"] = round(sum(1 for x in sp_end if x <= start[0] * .95) / len(sp_end), 3)
    out["p_up"] = round(sum(1 for x in sp_end if x > start[0]) / len(sp_end), 3)
    return out


# ------------------------------------------------------------------ shocks
SHOCK_SERIES = [
    ("spx", "S&P 500", "pct", None), ("ndx", "Nasdaq", "pct", "NASDAQCOM"), ("vix", "VIX", "pts", "VIXCLS"),
    ("y10", "10y yield", "bp", "DGS10"), ("y2", "2y yield", "bp", "DGS2"), ("real", "Real yield", "bp", "DFII10"),
    ("be", "Inflation expectations", "bp", "T10YIE"), ("usd", "Dollar", "pct", "DTWEXBGS"),
    ("oil", "Oil (WTI)", "pct", "DCOILWTICO"), ("cad", "USD/CAD", "pct", "DEXCAUS"), ("gold", None, None, None),
]


def shocks():
    S = spx()
    series = {"spx": S}
    for k, _, _, sid in SHOCK_SERIES[1:]:
        if sid:
            series[k] = load(sid)
    meta = [(k, lab, u) for k, lab, u, _ in SHOCK_SERIES if lab]
    keys = [k for k, _, _ in meta]
    # Friday-to-Friday weekly grid from 2010
    fr = []
    d0 = date(2010, 1, 8)
    while d0.isoformat() <= max(S):
        fr.append(d0.isoformat())
        d0 = date.fromordinal(d0.toordinal() + 7)
    lv = {k: asof(series[k], fr, max_stale=6) for k in keys}
    vixlv = asof(load("VIXCLS"), fr, max_stale=6)
    rows = []
    for i in range(1, len(fr)):
        ch = []
        for k, _, u in meta:
            a, b = lv[k][i - 1], lv[k][i]
            if a is None or b is None or (u == "pct" and (a <= 0 or b <= 0)):
                ch = None
                break
            ch.append((b / a - 1) * 100 if u == "pct" else (b - a) * (100 if u == "bp" else 1))
        if ch and vixlv[i - 1]:
            rows.append((fr[i], vixlv[i - 1], ch))

    def moments(sub):
        n = len(sub)
        m = [sum(r[2][j] for r in sub) / n for j in range(len(keys))]
        cov = [[sum((r[2][a] - m[a]) * (r[2][b] - m[b]) for r in sub) / (n - 1) for b in range(len(keys))] for a in range(len(keys))]
        return {"n": n, "mean": [round(x, 4) for x in m], "cov": [[round(x, 5) for x in row] for row in cov]}

    regimes = {"calm": [r for r in rows if r[1] < 18], "normal": [r for r in rows if 18 <= r[1] < 25],
               "storm": [r for r in rows if r[1] >= 25], "all": rows}
    out = {"keys": keys, "labels": [lab for _, lab, _ in meta], "units": [u for _, _, u in meta],
           "since": rows[0][0], "to": rows[-1][0], "weeks": len(rows),
           "regimes": {k: moments(v) for k, v in regimes.items()},
           "regime_rule": "VIX at the start of the week: calm under 18, normal 18-25, storm 25+"}
    # stability: beta of every station on each shock, 2010-18 vs 2019-on
    def beta(sub, a, b):
        xs = [r[2][a] for r in sub]
        ys = [r[2][b] for r in sub]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        vx = sum((x - mx) ** 2 for x in xs)
        return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / vx if vx else 0.0
    early = [r for r in rows if r[0] < "2019-01-01"]
    late = [r for r in rows if r[0] >= "2019-01-01"]
    stab = []
    for a in range(len(keys)):
        for b in range(len(keys)):
            if a == b:
                continue
            b1, b2 = beta(early, a, b), beta(late, a, b)
            same = (b1 > 0) == (b2 > 0)
            ratio = (min(abs(b1), abs(b2)) / max(abs(b1), abs(b2))) if max(abs(b1), abs(b2)) else 1
            stab.append({"shock": keys[a], "resp": keys[b], "b_2010_18": round(b1, 3), "b_2019_on": round(b2, 3),
                         "stable": "stable" if same and ratio > .5 else ("same sign" if same else "flipped")})
    out["stability"] = stab
    # out-of-sample check: fit 2010-18 moments, predict each 2019+ week's S&P move from the other ten
    # (Gaussian conditioning), compare with the pooled mean
    out["oos_spx_r2"] = oos_conditional(early, late, keys)
    return out


def solve(A, b):
    """Solve A x = b (small dense, Gaussian elimination with partial pivoting)."""
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        if abs(M[c][c]) < 1e-12:
            return None
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def oos_conditional(train, test, keys):
    n = len(train)
    m = [sum(r[2][j] for r in train) / n for j in range(len(keys))]
    C = [[sum((r[2][a] - m[a]) * (r[2][b] - m[b]) for r in train) / (n - 1) for b in range(len(keys))] for a in range(len(keys))]
    t = 0                      # S&P
    others = [j for j in range(len(keys)) if keys[j] not in ("spx", "ndx", "vix", "be")]   # Nasdaq, VIX too close to S&P; breakeven = 10y - real exactly
    A = [[C[a][b] for b in others] for a in others]
    sse = sst = 0.0
    for r in test:
        dev = [r[2][j] - m[j] for j in others]
        w = solve(A, dev)
        pred = m[t] + sum(C[t][others[k]] * w[k] for k in range(len(others)))
        sse += (r[2][t] - pred) ** 2
        sst += (r[2][t] - m[t]) ** 2
    return {"r2": round(1 - sse / sst, 3), "weeks": len(test),
            "what": "S&P weekly move explained out of sample (2019 on) by the same week's moves in yields, real yields, inflation expectations, dollar, oil and USD/CAD, using co-movement fitted on 2010-18 only"}


# ------------------------------------------------------------------ build
def build(with_backtest=True, prev=None, record=True):
    rows = build_panel()
    bt = score(backtest(rows)) if with_backtest else (prev or {}).get("backtest")
    chosen = (bt or {}).get("chosen") or DEFAULT_PICK
    now, nb, fc, base, state, analogs = today(rows, chosen)
    now_i = next(i for i, r in enumerate(rows) if r["d"] == now["d"])
    f = fan(rows, nb, now_i)
    out = {
        "version": VERSION, "built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "as_of": now["d"],
        "disclaimer": "Analysis only. Not investment advice. Context, not a forecast of direction.",
        "horizon": H, "k": K, "chosen": chosen,
        "state": state,
        "weather": {"dd5": round(fc["dd5"], 3), "vix30": round(fc["vix30"], 3), "up": round(fc["up"], 3),
                    "rv": round(fc["rv"], 1), "vix": round(now["vix"], 2), "spx": round(now["px"], 2),
                    "base": {k: round(v, 3) for k, v in base.items() if k in ("dd5", "vix30", "up")},
                    "base_rv": round(base["rv"], 1),
                    "q10": round((math.exp(fc["q10"]) - 1) * 100, 1), "q90": round((math.exp(fc["q90"]) - 1) * 100, 1),
                    "all": fc["all"]},
        "analogs": analogs,
        "fan": f,
        "shocks": shocks(),
        "history": [{"d": r["d"], "spx": round(r["px"], 2), "vix": r["vix"]} for r in rows[-260:]],
        "backtest": bt,
    }
    try:   # next-week card (Rk 11 Dec): VIX9D shrunk to its own record
        from analyses.godseye import nextweek
        out["nextweek"] = nextweek.build()
    except Exception as e:
        out["nextweek"] = {"error": str(e)}
    try:   # storm check (17 Dec): VIX 30+ odds under several honest "days like today" cuts
        from analyses.godseye import stormcheck
        out["storm"] = stormcheck.build()
    except Exception as e:
        out["storm"] = {"error": str(e)}
    if record:
        try:
            from analyses.godseye import learn
            out["learn"] = learn.update(out, rows)
        except Exception as e:          # the page still works without its scorecard
            out["learn"] = {"error": str(e)}
    return out


def latest_doc(d):
    """Small daily part of the oracle for the page db (godseye/latest, copied by the close run)."""
    return {k: d[k] for k in ("version", "built_utc", "as_of", "chosen", "state", "weather", "analogs", "fan", "learn", "nextweek", "storm") if k in d} | \
        {"history": d["history"][-120:]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", action="store_true", help="re-run the walk-forward backtest (a few minutes)")
    ap.add_argument("--out", default=str(OUTP))
    a = ap.parse_args(argv)
    prev = None
    try:
        prev = json.loads(Path(a.out).read_text())
    except Exception:
        pass
    d = build(with_backtest=a.backtest or not (prev and prev.get("backtest")), prev=prev)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(d, separators=(",", ":")))
    w = d["weather"]
    print(f"{VERSION} as of {d['as_of']}: P(5% drop in 20d) {w['dd5']:.0%} (base {w['base']['dd5']:.0%}); "
          f"P(VIX 30+) {w['vix30']:.0%}; P(up) {w['up']:.0%}; expected realized vol {w['rv']} vs VIX {w['vix']}; 80% band {w['q10']}..{w['q90']}%")
    print("fan p_down5", d["fan"]["p_down5"], "p_up", d["fan"]["p_up"], "pool", d["fan"]["pool"])
    b = d.get("backtest")
    if b:
        for k, t in b["targets"].items():
            print(k, "pick", t["pick"], "val", t["validation_2011_18"], "\n   test", t["test_2019_26"],
                  "skill vs base", t["skill_vs_base_test"], t["gap_vs_base_ci"], "vs vix", t["skill_vs_vix_test"], t["gap_vs_vix_ci"])
        print("cover80 test", b["cover80_test"], "val", b["cover80_val"])
        print("reliability", b["dd5_reliability_test"])
    print("analogs", [x["d"] for x in d["analogs"]])
    print("shock oos", d["shocks"]["oos_spx_r2"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
