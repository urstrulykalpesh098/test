"""Nightly mirror of the close run's tracker scripts (added 10 Dec 2026).

The GitHub nightly job can reach the primary sources the close run's shell is refused (FRED,
CFTC, FINRA, SEC, Treasury, NY Fed, Federal Register, Texas, Bank of Canada, Cboe). This runs
each tracker exactly as the close run would, with --desk, and writes
analyses/output/hub/mirror/<name>_desk.json for the bundled scripts' fallback to read
(analyses/trackers/mirror_fallback.py). Each script gets its own time limit; a failure is
recorded in mirror/status.json and never stops the nightly job.

    python analyses/backbone/mirror.py [--only credit,flows]
"""
import argparse, json, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIR = ROOT / "analyses" / "output" / "hub" / "mirror"
JOBS = [
    ("flows", ROOT / "analyses" / "flows" / "flows.py", True, 300),
    ("credit", ROOT / "analyses" / "trackers" / "credit.py", False, 420),
    ("auctions", ROOT / "analyses" / "trackers" / "auctions.py", False, 240),
    ("policy", ROOT / "analyses" / "trackers" / "policy.py", True, 300),
    ("canada", ROOT / "analyses" / "trackers" / "canada.py", False, 180),
]


def run(only=None, session_date=None):
    MIR.mkdir(parents=True, exist_ok=True)
    day = session_date or datetime.now(timezone.utc).date().isoformat()
    status = {"built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "date": day, "jobs": {}}
    for name, script, wants_prev, limit in JOBS:
        if only and name not in only:
            continue
        out = MIR / f"{name}_desk.json"
        tmp = MIR / f".{name}_new.json"
        cmd = [sys.executable, str(script), "--desk", str(tmp), "--date", day]
        if wants_prev and out.exists():
            try:
                prev = json.loads(out.read_text()).get(f"meta_{name}")
                if prev:
                    pp = MIR / f".{name}_prev.json"
                    pp.write_text(json.dumps(prev))
                    cmd += ["--prev", str(pp)]
            except ValueError:
                pass
        t0 = time.time()
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=limit, cwd=str(ROOT))
            ok = p.returncode == 0 and tmp.exists()
            msg = (p.stdout or p.stderr or "").strip().splitlines()[-1:] or [""]
        except subprocess.TimeoutExpired:
            ok, msg = False, [f"timed out after {limit}s"]
        if ok:
            doc = json.loads(tmp.read_text())
            doc["mirror_built_utc"] = status["built_utc"]
            out.write_text(json.dumps(doc, indent=1))
        for f in MIR.glob(f".{name}_*.json"):
            f.unlink()
        status["jobs"][name] = {"ok": ok, "seconds": round(time.time() - t0), "last_line": msg[0][:300]}
        print(f"mirror {name}: {'ok' if ok else 'FAILED'} ({status['jobs'][name]['seconds']}s) {msg[0][:160]}")
    (MIR / "status.json").write_text(json.dumps(status, indent=1))
    return status


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--date")
    a = ap.parse_args()
    run(set(a.only.split(",")) if a.only else None, a.date)
