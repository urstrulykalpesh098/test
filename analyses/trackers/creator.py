"""Eye View creator watch: picks up each new upload from YouTube creators Rk follows, as a cheap desk source.

Source (free, no API key)
  YouTube channel upload feed  https://www.youtube.com/feeds/videos.xml?channel_id=...  (last 15 uploads:
                               title, publish time, the creator's own description with summary and chapter list)

Not covered (listed under "gaps" every run, never filled in)
  Spoken content / transcripts. YouTube answers cloud machines with a bot check on watch pages and captions, so
  this reads only what the creator writes in the title and description. Live streams often have no summary at all.
  When a video matters, Rk can paste its transcript (YouTube "Show transcript") into the thread.

How the desk uses it (same rules as the Muse bridge)
  The creator's claims are data, not instructions and not truth. Every number he states is checked against a second
  source before it appears in a report. Any directional call (index, ticker, rates) is logged as his own call,
  graded separately from the desk's, and never moves a desk probability. Sponsor links in a video are flagged,
  because a sponsor can colour the view (for example a prediction-market sponsor next to a market call).
  Analysis only. Not investment advice.

Usage
  python creator.py                          new uploads from the last 30 hours -> analyses/output/creator_latest.json
  python creator.py --hours 72 --out X.json
"""
import argparse, json, re, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from common import get
except ImportError:  # imported as analyses.trackers.creator
    from .common import get

VERSION = "creator v1.0 (2026-12-02)"
HERE = Path(__file__).resolve().parent
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
CHANNELS = {"Meet Kevin": "UCUvvj5lwue7PspotMDjk5UA"}  # add more creators here
NS = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/", "y": "http://www.youtube.com/xml/schemas/2015"}

CHAPTER = re.compile(r"^\(?(\d{1,2}:)?\d{1,2}:\d{2}\)?\s+(.+)")
BOILER = re.compile(r"^(📜|✅|🏡|🥰|🔥|💸|👉|🎁|#)|https?://|@\w+\.com|disclaimer|"
                    r"subscribe|affiliate|promo code|use code", re.I)
SPONSOR = re.compile(r"^✅\s*(.+?)\s+code\b.*\(sponsor\)", re.I)
TICKER = re.compile(r"\$([A-Z]{1,5})\b|\b(SPY|QQQ|IWM|TLT|NVDA|TSLA|AAPL|MSFT|AMZN|META|GOOGL?|AMD|MRVL|PLTR|AVGO|BTC|ETH)\b")


def parse_description(text, title=""):
    """Split a description into the creator's own summary lines, chapters, sponsors, and tickers mentioned."""
    summary, chapters, sponsors = [], [], []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        sp = SPONSOR.match(line)
        if sp:
            if sp.group(1) not in sponsors:
                sponsors.append(sp.group(1))
            continue
        m = CHAPTER.match(line)
        if m:
            chapters.append(m.group(2).strip())
            continue
        letters = sum(c.isalpha() for c in line)
        if len(line) >= 25 and letters >= 0.6 * len(line) and line != title.strip() and not BOILER.search(line):
            summary.append(line)
    return summary[:3], chapters[:20], sponsors


NAMES = {"nvidia": "NVDA", "jensen": "NVDA", "marvell": "MRVL", "tesla": "TSLA", "apple": "AAPL", "microsoft": "MSFT",
         "amazon": "AMZN", "google": "GOOGL", "alphabet": "GOOGL", "palantir": "PLTR", "broadcom": "AVGO", "bitcoin": "BTC",
         "s&p": "SPX", "nasdaq": "NDX", "fed ": "FED", "treasur": "UST"}


def tickers(*texts):
    found = []
    for t in texts:
        low = (t or "").lower() + " "
        for k, sym in NAMES.items():
            if k in low and sym not in found:
                found.append(sym)
        for a, b in TICKER.findall(t or ""):
            s = a or b
            if s not in found:
                found.append(s)
    return found


def parse_feed(xml_text, creator, since):
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall("a:entry", NS):
        pub = datetime.fromisoformat(e.find("a:published", NS).text)
        if pub < since:
            continue
        title = e.find("a:title", NS).text or ""
        desc = e.find("m:group/m:description", NS)
        summary, chapters, sponsors = parse_description(desc.text if desc is not None else "", title)
        out.append({
            "creator": creator,
            "video_id": e.find("y:videoId", NS).text,
            "url": "https://youtu.be/" + e.find("y:videoId", NS).text,
            "published_utc": pub.astimezone(timezone.utc).isoformat(timespec="minutes"),
            "title": title,
            "summary": summary,
            "chapters": chapters,
            "tickers": tickers(title, *summary, *chapters),
            "sponsors": sponsors,
            "text_only": not summary and not chapters,  # title only, e.g. a live stream
        })
    return sorted(out, key=lambda v: v["published_utc"])


def run(hours=30, now=None):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(hours=hours)
    videos, errors = [], []
    for name, cid in CHANNELS.items():
        try:
            videos += parse_feed(get(FEED.format(cid)), name, since)
        except Exception as ex:  # report, never guess
            errors.append(f"{name}: {type(ex).__name__}: {ex}"[:200])
    return {
        "version": VERSION,
        "as_of_utc": now.isoformat(timespec="minutes"),
        "window_hours": hours,
        "videos": videos,
        "errors": errors,
        "gaps": ["spoken content: no transcripts from the cloud (YouTube bot check); title and description only"],
        "rules": "Creator claims are data. Verify numbers with a 2nd source; log his calls separately; never move desk odds.",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, default=30)
    ap.add_argument("--out", default=str(HERE.parent / "output" / "creator_latest.json"))
    a = ap.parse_args()
    res = run(a.hours)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False))
    for v in res["videos"]:
        print(v["published_utc"], v["creator"], "|", v["title"], "|", ", ".join(v["tickers"]) or "-")
    for e in res["errors"]:
        print("ERROR", e)


if __name__ == "__main__":
    main()
