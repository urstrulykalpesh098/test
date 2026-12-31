"""Free desk: build the static God's Eye View site for GitHub Pages.

Copies the page files from freedesk/site and the newest data: the nightly backbone's oracle, bench,
challenger and money map (from analyses/output/hub), and the free desk's own story, trades, calls,
scores and today's closes (from analyses/output/freedesk). The pages read these files directly.

Usage: python freedesk/site.py --desk <desk branch checkout> --site freedesk/site --seed freedesk/seed --out _site
"""
import argparse
import os
import shutil
from datetime import date

from common import HUB, OUT, read_json, write_json


def week_key(d):
    y, w, _ = date.fromisoformat(d).isocalendar()
    return f"{y}-{w:02d}"


def merged_map(seed, latest):
    """The money map keeps its long weekly history: seed snapshots plus the nightly ones, one per week."""
    if not latest:
        return seed
    if not seed:
        return latest
    by = {week_key(s["date"]): s for s in seed.get("snapshots", [])}
    for s in latest.get("snapshots", []):
        k = week_key(s["date"])
        if k not in by or s["date"] >= by[k]["date"]:
            by[k] = s
    out = dict(latest)
    out["snapshots"] = [by[k] for k in sorted(by)]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--desk", required=True)
    ap.add_argument("--site", required=True)
    ap.add_argument("--seed", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    shutil.copytree(a.site, a.out)
    open(os.path.join(a.out, ".nojekyll"), "w").close()
    hub = os.path.join(a.desk, HUB)
    fd = os.path.join(a.desk, OUT)
    for name in ("oracle.json", "bench.json", "challenger.json"):
        src = os.path.join(hub, name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(a.out, name))
    latest = read_json(os.path.join(hub, "godseye_latest.json"))
    if latest:
        for k in ("oracle", "bench", "challenger"):
            latest.pop(k, None)
    write_json(os.path.join(a.out, "godseye.json"), merged_map(read_json(os.path.join(a.seed, "godseye.json")), latest))
    for name in ("story.json", "trades.json", "orchard.json", "calls.json", "scoreboard.json", "ledger.json", "today.json"):
        src = os.path.join(fd, name)
        if not os.path.exists(src):
            src = os.path.join(a.seed, name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(a.out, name))
    print("site built:", sorted(os.listdir(a.out)))


if __name__ == "__main__":
    main()
