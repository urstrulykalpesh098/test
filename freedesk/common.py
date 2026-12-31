"""Shared helpers for the free desk: data loading, maths, dates. Standard library only."""
import csv
import json
import math
import os
from datetime import date, datetime, timedelta, timezone

HIST = "analyses/data/history"        # inside the desk branch checkout
OUT = "analyses/output/freedesk"      # where the free desk keeps its state (desk branch)
HUB = "analyses/output/hub"           # nightly backbone outputs (desk branch)

# NYSE full-day holidays the calendar can't infer. Used only to name the NEXT session;
# grading always uses the dates that really appear in the Cboe files.
HOLIDAYS = {
    "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
    "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_series(desk, name):
    """Return [(date_str, float)] sorted by date from a backbone CSV (date,value)."""
    path = os.path.join(desk, HIST, name + ".csv")
    rows = []
    with open(path, newline="") as f:
        for r in csv.reader(f):
            if len(r) < 2 or not r[0][:1].isdigit():
                continue
            try:
                v = float(r[1])
            except ValueError:
                continue
            rows.append((r[0], v))
    rows.sort()
    return rows


def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def rms(xs):
    return math.sqrt(sum(x * x for x in xs) / len(xs)) if xs else 0.0


def next_session(d):
    """Next NYSE trading day after date string d (weekends + HOLIDAYS)."""
    x = date.fromisoformat(d)
    while True:
        x += timedelta(days=1)
        if x.weekday() < 5 and x.isoformat() not in HOLIDAYS:
            return x.isoformat()


def short_day(d):
    x = date.fromisoformat(d)
    return x.strftime("%a %-d %b")
