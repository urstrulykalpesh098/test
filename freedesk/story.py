"""Free desk: the morning Market Weather story for God's Eye View's "Today" section.

Always writes a numbers-only story from the Cboe closes, the open calls and the next-week card.
If the secret GEMINI_API_KEY is set, it also asks Google's Gemini (free tier, with Google Search) to
write the plain-words parts: why each day moved, today's events, the thing to watch, word cards, and
the "why" and lesson for yesterday's paper trade. Anything the AI returns is treated as text data:
it is checked, trimmed and only placed into known fields; the page escapes it again when it shows it.
If the AI call fails for any reason, the numbers-only story is published and the run still succeeds.

Usage: python freedesk/story.py --desk <desk branch checkout>
"""
import argparse
import json
import os
import re
import urllib.error
import urllib.request

from common import HUB, OUT, load_series, now_utc, read_json, short_day, write_json

MODEL = os.environ.get("FREEDESK_MODEL", "gemini-2.5-flash")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
TERM_KEYS = "vix vix9d sp500 range swing long short spy thesis reasons challenger basebuy strain".split()


def pct(a, b):
    return (a / b - 1) * 100


def clean(s, n=400):
    if not isinstance(s, str):
        return ""
    s = re.sub(r"[\x00-\x08\x0b-\x1f<>]", "", s).strip()
    return s[:n]


def https(u):
    return u if isinstance(u, str) and u.startswith("https://") and len(u) < 800 else None


def numbers_story(desk, prev):
    spx = load_series(desk, "CBOE_SPX")
    vix = dict(load_series(desk, "CBOE_VIX"))
    v9 = dict(load_series(desk, "CBOE_VIX9D"))
    calls = read_json(os.path.join(desk, OUT, "calls.json"), {})
    last, close = spx[-1]
    prev_d, prev_c = spx[-2]
    ch = pct(close, prev_c)
    old_why = {r.get("date"): r.get("why", "") for r in (prev or {}).get("recap", []) if isinstance(r, dict)}
    recap = []
    for i in range(len(spx) - 5, len(spx)):
        d, c = spx[i]
        recap.append({"date": d, "close": round(c, 2), "chg_pct": round(pct(c, spx[i - 1][1]), 2),
                      "why": old_why.get(d, "")})
    word = "rose" if ch >= 0 else "fell"
    calm = "A calm day." if abs(ch) < 0.5 else ("A rough day." if abs(ch) >= 1.5 else "A moderate day.")
    story = {
        "date": calls.get("for") or last, "kind": "morning", "made_at": now_utc(), "by": "free desk (numbers only)",
        "headline": f"{calm} Stocks {word} {abs(ch):.1f}%.", "headline_em": f"{abs(ch):.1f}%",
        "spx": round(close, 2), "spx_prev": round(prev_c, 2), "vix": vix.get(last), "vix_prev": vix.get(prev_d),
        "vix9d": v9.get(last), "recap": recap,
        "wind_title": "What moved", "chain": [], "clue": "",
        "today": [{"time": "", "what": "Today's events weren't checked this morning.",
                   "why": "The written story needs the free Gemini key; the numbers above are official."}],
        "next_days": [],
        "watch": {"title": "Today's calls",
                  "text": "; ".join(c.get("claim", "") + f" ({round(c.get('prob', 0) * 100)}%)" for c in calls.get("calls", []))},
        "words": {}, "sources": [{"name": "Cboe index history (nightly copy)",
                                  "url": "https://github.com/urstrulykalpesh098/test/tree/claude/miro-fish-7vjyrd/analyses/data/history"}],
    }
    return story, spx, calls


PROMPT = """You write the morning "Market Weather" note for a beginner who is learning the US stock market.
Use Google Search to find what actually happened. Today is {today} (US Eastern time). Plain words, short sentences,
no jargon without an explanation, never trading advice. Mark guesses as your read. Never invent numbers:
use the closes given below; if you can't find a reason, say "not found".

Facts (official Cboe closes): {facts}

Return ONLY one JSON object, no prose around it, with these keys:
"headline": one short sentence about the last session (max 70 characters),
"headline_em": the few words of it to highlight,
"why_by_date": {{"YYYY-MM-DD": "1-2 plain sentences on why the S&P moved that day"}} for each recap date,
"wind_title": a one-line title for why the last session moved,
"chain": 4 to 6 items {{"kind": "fact" or "read", "text": "...", "note": "optional"}} (cause and effect for the last session),
"clue": one sentence on the tell that points to the real cause, or "",
"today": items {{"time": "8:30", "what": "...", "why": "..."}} for today's US events in ET (consensus and prior where known),
"next_days": items {{"when": "Tue 5", "what": "...", "why": "..."}} for the next 4 sessions,
"watch": {{"title": "...", "text": "your read, one or two sentences"}},
"words": {{"key": {{"t": "...", "what": "...", "why": "why it is called that", "ex": "an everyday example"}}}} for up to 4 market words you used,
"trade_why": one plain sentence on what moved the market on {last}, with the source name,
"trade_lesson": one plain sentence a learner can keep, about the paper trade described in the facts.
Wrap market words in the text as [shown words](term:key), using keys {keys} or a key you define in "words".
"""


def ask_gemini(key, prompt):
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "tools": [{"google_search": {}}],
                       "generationConfig": {"temperature": 0.3}}).encode()
    req = urllib.request.Request(URL.format(m=MODEL), data=body, method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=120) as r:
        resp = json.load(r)
    cand = (resp.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []))
    m = re.search(r"\{.*\}", text, re.S)
    data = json.loads(m.group(0)) if m else {}
    srcs = []
    for ch in (cand.get("groundingMetadata") or {}).get("groundingChunks", []) or []:
        w = ch.get("web") or {}
        u = https(w.get("uri"))
        if u:
            srcs.append({"name": clean(w.get("title") or "web source", 80), "url": u})
    return data, srcs[:8]


def as_list(x):
    return x if isinstance(x, list) else []


def merge_ai(story, data, srcs):
    if not isinstance(data, dict) or not data:
        return False
    if clean(data.get("headline"), 90):
        story["headline"] = clean(data["headline"], 90)
        story["headline_em"] = clean(data.get("headline_em"), 40)
    why = data.get("why_by_date") if isinstance(data.get("why_by_date"), dict) else {}
    for r in story["recap"]:
        if clean(why.get(r["date"])):
            r["why"] = clean(why[r["date"]], 300)
    story["wind_title"] = clean(data.get("wind_title"), 90) or story["wind_title"]
    story["chain"] = [{"kind": "fact" if c.get("kind") == "fact" else "read", "text": clean(c.get("text"), 200),
                       "note": clean(c.get("note"), 160)}
                      for c in as_list(data.get("chain"))[:6] if isinstance(c, dict) and clean(c.get("text"))]
    story["clue"] = clean(data.get("clue"), 300)
    story["today"] = [{"time": clean(e.get("time"), 10), "what": clean(e.get("what"), 120), "why": clean(e.get("why"), 200)}
                      for e in as_list(data.get("today"))[:8] if isinstance(e, dict) and clean(e.get("what"))]
    story["next_days"] = [{"when": clean(e.get("when"), 12), "what": clean(e.get("what"), 120), "why": clean(e.get("why"), 200)}
                          for e in as_list(data.get("next_days"))[:8] if isinstance(e, dict) and clean(e.get("what"))]
    w = data.get("watch") if isinstance(data.get("watch"), dict) else {}
    if clean(w.get("text")):
        story["watch"] = {"title": clean(w.get("title"), 90), "text": clean(w.get("text"), 400)}
    words = {}
    wd = data.get("words") if isinstance(data.get("words"), dict) else {}
    for k, v in list(wd.items())[:4]:
        if isinstance(v, dict) and re.fullmatch(r"[a-z0-9_]{1,20}", str(k)):
            words[k] = {f: clean(v.get(f), 240) for f in ("t", "what", "why", "ex")}
    story["words"] = words
    if srcs:
        story["sources"] = srcs + story["sources"]
    story["by"] = f"free desk + {MODEL} with Google Search"
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--desk", required=True)
    a = ap.parse_args(argv)
    out = os.path.join(a.desk, OUT)
    prev = read_json(os.path.join(out, "story.json"), {})
    story, spx, calls = numbers_story(a.desk, prev)
    trades = read_json(os.path.join(out, "trades.json"), {"items": [], "curve": []})
    done = next((i for i in reversed(trades.get("items", [])) if i.get("result")), None)
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    used_ai = False
    if key:
        facts = {"recap": story["recap"], "vix": story["vix"], "vix_prev": story["vix_prev"], "vix9d": story["vix9d"],
                 "open_calls": calls.get("calls", []),
                 "paper_trade": {"for": done and done.get("for"), "call": "long S&P (base rate 54%)",
                                 "result_pct": done and done["result"].get("spy_pct")},
                 "next_week": ((read_json(os.path.join(a.desk, HUB, "oracle.json"), {}) or {}).get("nextweek") or {})}
        for k in ("twins",):
            facts["next_week"].pop(k, None)
        prompt = PROMPT.format(today=story["date"], facts=json.dumps(facts, default=str)[:6000],
                               last=spx[-1][0], keys=", ".join(TERM_KEYS))
        try:
            data, srcs = ask_gemini(key, prompt)
            used_ai = merge_ai(story, data, srcs)
            if used_ai and done and done.get("result", {}).get("by") == "free desk" and not done["result"].get("lesson"):
                tw, tl = clean(data.get("trade_why"), 300), clean(data.get("trade_lesson"), 240)
                if tw:
                    done["result"]["why"] = done["result"]["why"] + " " + tw
                if tl:
                    done["result"]["lesson"] = tl
                write_json(os.path.join(out, "trades.json"), trades)
        except (urllib.error.URLError, ValueError, KeyError, TypeError, AttributeError, TimeoutError, OSError) as e:
            print("AI step skipped:", type(e).__name__)
    else:
        print("No GEMINI_API_KEY secret: numbers-only story.")
    write_json(os.path.join(out, "story.json"), story)
    print("story for", story["date"], "| AI used:", used_ai)


if __name__ == "__main__":
    main()
