"""Free desk: the Sunday "Market Orchard" (the week's big picture inside God's Eye View).

Needs the secret GEMINI_API_KEY (Google's free Gemini with Google Search). Without it the last orchard
stays on the page, with its own week label, so nothing false is shown. The numbers (the S&P's week and
the 10-year rate) come from the official files; the AI writes only the story parts, which are checked
and trimmed like the morning story.

Usage: python freedesk/orchard.py --desk <desk branch checkout>
"""
import argparse
import json
import os
import re
from datetime import date, timedelta

from common import OUT, load_series, now_utc, read_json, write_json
from story import ask_gemini, clean, https

ALLOWED_FX = {"rate", "cloud", "droop", "stake", "weeds", "tip"}

PROMPT = """You write the weekly "Market Orchard" for a beginner learning the US stock market. The week is told as an
orchard: interest rates are frost, young AI and chip trees bear fruit far in the future (so frost hurts them most),
old steady trees bear fruit now, the pond is the safe 10-year Treasury rate, and risky borrowing is weeds at the fence.
Use Google Search for what happened in US markets in the week ending {friday}. Plain words, short sentences, facts only
from official data or two sources, guesses labelled, never advice. Official numbers: {facts}

Return ONLY one JSON object with keys:
"title": one plain sentence telling the week as orchard weather, "title_em": the few words of it to highlight,
"young_text": one sentence naming this week's young trees (optional),
"trees": 2 old trees and up to 4 young, each {{"name","sub" (a few words),"old": 1 or 0,"m": the week's % move or null,"txt": one sentence}},
"steps_title": a short title, "steps": 4-6 cause-and-effect steps {{"kind": "fact"|"read"|"guess","text","note" (optional),"fx": one of rate, cloud, droop, stake, weeds, tip}},
"watch": {{"title","text" (your read),"items": [{{"d": "Tue 15","text"}}] for next week's key dates}},
"words": {{"key": {{"t","what","why","ex"}}}} for up to 3 market words not in: ppi retail witch pv earn options sp500 nasdaq vix fed infl ten bond junk chips dc range strain storm,
"foot": a one-line sources note.
Wrap market words as [shown words](term:key)."""


def week_numbers(desk):
    spx = load_series(desk, "CBOE_SPX")
    ten = load_series(desk, "DGS10")
    last = date.fromisoformat(spx[-1][0])
    friday = last - timedelta(days=(last.weekday() - 4) % 7)
    end = [r for r in spx if r[0] <= friday.isoformat()][-1]
    start = [r for r in spx if r[0] <= (friday - timedelta(days=7)).isoformat()][-1]
    r_end = [r for r in ten if r[0] <= friday.isoformat()][-1]
    r_start = [r for r in ten if r[0] <= (friday - timedelta(days=7)).isoformat()][-1]
    monday = friday - timedelta(days=4)
    return {"week_of": monday.isoformat(), "friday": friday.isoformat(),
            "spx_chg": round((end[1] / start[1] - 1) * 100, 2), "spx_close": end[1],
            "rate": r_end[1], "rate_start": r_start[1]}


def build(nums, data):
    def num(x):
        return x if isinstance(x, (int, float)) and abs(x) < 100 else None
    trees = []
    for t in (data.get("trees") if isinstance(data.get("trees"), list) else [])[:6]:
        if isinstance(t, dict) and clean(t.get("name")):
            trees.append({"name": clean(t["name"], 40), "sub": clean(t.get("sub"), 60), "old": 1 if t.get("old") else 0,
                          "m": num(t.get("m")), "txt": clean(t.get("txt"), 200)})
    steps = []
    for s in (data.get("steps") if isinstance(data.get("steps"), list) else [])[:6]:
        if isinstance(s, dict) and clean(s.get("text")):
            steps.append({"kind": s.get("kind") if s.get("kind") in ("fact", "read", "guess") else "read",
                          "text": clean(s["text"], 220), "note": clean(s.get("note"), 160),
                          "fx": s.get("fx") if s.get("fx") in ALLOWED_FX else "cloud"})
    w = data.get("watch") if isinstance(data.get("watch"), dict) else {}
    items = [{"d": clean(i.get("d"), 12), "text": clean(i.get("text"), 160)}
             for i in (w.get("items") if isinstance(w.get("items"), list) else [])[:6] if isinstance(i, dict)]
    words = {}
    wd = data.get("words") if isinstance(data.get("words"), dict) else {}
    for k, v in list(wd.items())[:3]:
        if isinstance(v, dict) and re.fullmatch(r"[a-z0-9_]{1,20}", str(k)):
            words[k] = {f: clean(v.get(f), 240) for f in ("t", "what", "why", "ex")}
    if not clean(data.get("title")) or len(trees) < 2 or len(steps) < 3:
        return None
    d = date.fromisoformat(nums["week_of"])
    return {"week_of": nums["week_of"], "made_at": now_utc(), "kind": "sunday",
            "label": f"The week of {d.day} {d.strftime('%B %Y')}",
            "title": clean(data["title"], 160), "title_em": clean(data.get("title_em"), 60),
            "money_label": "$1,000 in the [S&P 500](term:sp500) a week ago is now",
            "spx_chg": nums["spx_chg"], "rate": nums["rate"], "rate_start": nums["rate_start"],
            "young_text": clean(data.get("young_text"), 240), "trees": trees,
            "steps_title": clean(data.get("steps_title"), 80) or "How the week unfolded", "steps": steps,
            "watch": {"title": clean(w.get("title"), 90), "text": clean(w.get("text"), 400), "items": items},
            "words": words, "foot": clean(data.get("foot"), 200) or "Cboe and FRED official closes; story by Gemini with Google Search."}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--desk", required=True)
    a = ap.parse_args(argv)
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        print("No GEMINI_API_KEY secret: the orchard keeps last week's edition.")
        return
    nums = week_numbers(a.desk)
    old = read_json(os.path.join(a.desk, OUT, "orchard.json"), {})
    if old.get("week_of") == nums["week_of"]:
        print("orchard already written for", nums["week_of"])
        return
    try:
        data, _ = ask_gemini(key, PROMPT.format(friday=nums["friday"], facts=json.dumps(nums)))
        orch = build(nums, data if isinstance(data, dict) else {})
    except Exception as e:  # the page keeps last week's edition
        print("orchard skipped:", type(e).__name__)
        return
    if orch:
        write_json(os.path.join(a.desk, OUT, "orchard.json"), orch)
        print("orchard written for", nums["week_of"])
    else:
        print("orchard skipped: the AI answer was incomplete")


if __name__ == "__main__":
    main()
