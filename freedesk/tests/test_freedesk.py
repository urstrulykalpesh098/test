"""Offline checks for the free desk. Run: python -m unittest discover -s freedesk/tests"""
import json
import math
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import common  # noqa: E402
import desk  # noqa: E402
import story  # noqa: E402

DESK_DIR = os.environ.get("DESK_DIR", "")


def fake_desk(root, days=40):
    h = os.path.join(root, common.HIST)
    os.makedirs(h)
    os.makedirs(os.path.join(root, common.HUB))
    d = __import__("datetime").date(2026, 11, 2)
    spx, vix = 7000.0, 18.0
    rows = []
    while len(rows) < days:
        if d.weekday() < 5:
            rows.append(d.isoformat())
        d += __import__("datetime").timedelta(days=1)
    with open(os.path.join(h, "CBOE_SPX.csv"), "w") as f, open(os.path.join(h, "CBOE_VIX.csv"), "w") as g, \
            open(os.path.join(h, "CBOE_VIX3M.csv"), "w") as k, open(os.path.join(h, "CBOE_VIX9D.csv"), "w") as m:
        for x in ("f", "g", "k", "m"):
            locals()[x].write("date,value\n")
        for i, day in enumerate(rows):
            spx *= 1 + 0.01 * math.sin(i)
            vix *= 1 + 0.05 * math.cos(i)
            f.write(f"{day},{spx:.2f}\n"); g.write(f"{day},{vix:.2f}\n")
            k.write(f"{day},{vix + 1:.2f}\n"); m.write(f"{day},{vix - 1:.2f}\n")
    return rows


class Calls(unittest.TestCase):
    def test_matches_claude_desk(self):
        """Replays the Claude desk's own call for Wed 23 Dec 2026 (7,200-7,435 at 85.8%; VIX 15.1-19.9)."""
        if not DESK_DIR or not os.path.exists(os.path.join(DESK_DIR, common.HIST, "CBOE_SPX.csv")):
            self.skipTest("no desk checkout")
        spx = common.load_series(DESK_DIR, "CBOE_SPX")
        vix = common.load_series(DESK_DIR, "CBOE_VIX")
        v3 = dict(common.load_series(DESK_DIR, "CBOE_VIX3M"))
        c = {x["kind"]: x for x in desk.make_calls("2026-12-22", spx, vix, v3)["calls"]}
        self.assertEqual((c["range"]["lo"], c["range"]["hi"]), (7200, 7435))
        self.assertAlmostEqual(c["range"]["prob"], 0.858, places=3)
        self.assertEqual((c["vix"]["lo"], c["vix"]["hi"]), (15.1, 19.9))

    def test_next_session_skips_holidays(self):
        self.assertEqual(common.next_session("2026-12-31"), "2027-01-04")
        self.assertEqual(common.next_session("2027-01-15"), "2027-01-19")


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.rows = fake_desk(self.tmp)
        self.seed = os.path.join(self.tmp, "seed")
        os.makedirs(self.seed)
        st = json.load(open(os.path.join(HERE, "seed", "state.json")))
        st["last_date"] = self.rows[29]
        spx = dict(common.load_series(self.tmp, "CBOE_SPX"))
        vix = dict(common.load_series(self.tmp, "CBOE_VIX"))
        st["open"] = desk.make_calls(self.rows[29], common.load_series(self.tmp, "CBOE_SPX"),
                                     common.load_series(self.tmp, "CBOE_VIX"), {})
        st["ledger"] = []
        json.dump(st, open(os.path.join(self.seed, "state.json"), "w"))
        for n in ("trades.json", "story.json", "orchard.json"):
            shutil.copy(os.path.join(HERE, "seed", n), self.seed)
        self.spx, self.vix = spx, vix

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_catch_up_and_idempotent(self):
        desk.main(["--desk", self.tmp, "--seed", self.seed])
        out = os.path.join(self.tmp, common.OUT)
        st = json.load(open(os.path.join(out, "state.json")))
        self.assertEqual(st["last_date"], self.rows[-1])
        self.assertEqual(len(st["ledger"]), 3 * 10)
        eq = st["book"]["equity"]
        desk.main(["--desk", self.tmp, "--seed", self.seed])
        st2 = json.load(open(os.path.join(out, "state.json")))
        self.assertEqual(st2["book"]["equity"], eq)
        self.assertEqual(len(st2["ledger"]), 30)
        for x in st2["ledger"]:
            self.assertAlmostEqual(x["brier"], (x["prob"] - (1 if x["hit"] else 0)) ** 2, places=3)
        tr = json.load(open(os.path.join(out, "trades.json")))
        self.assertIsNone(tr["items"][-1]["result"])
        self.assertIsNotNone(tr["items"][-2]["result"])

    def test_story_numbers_and_ai_merge(self):
        desk.main(["--desk", self.tmp, "--seed", self.seed])
        os.environ.pop("GEMINI_API_KEY", None)
        story.main(["--desk", self.tmp])
        s = json.load(open(os.path.join(self.tmp, common.OUT, "story.json")))
        self.assertEqual(len(s["recap"]), 5)
        fake = {"headline": "Calm <script>x</script> day", "why_by_date": {s["recap"][-1]["date"]: "Rates fell."},
                "chain": [{"kind": "fact", "text": "Yields fell"}, "junk"], "words": ["bad"],
                "watch": {"title": "Jobs", "text": "Friday's report."}}
        ok = story.merge_ai(s, fake, [{"name": "x", "url": "https://example.com"}])
        self.assertTrue(ok)
        self.assertNotIn("<", s["headline"])
        self.assertEqual(s["recap"][-1]["why"], "Rates fell.")
        self.assertEqual(len(s["chain"]), 1)
        self.assertEqual(s["words"], {})


if __name__ == "__main__":
    unittest.main()


class FakeGemini(unittest.TestCase):
    def test_parse_grounded_answer(self):
        import io
        import urllib.request
        body = {"candidates": [{"content": {"parts": [{"text": "Here you go:\n```json\n{\"headline\": \"Calm day\", \"trees\": []}\n```"}]},
                                "groundingMetadata": {"groundingChunks": [
                                    {"web": {"uri": "https://vertexaisearch.cloud.google.com/x", "title": "reuters.com"}},
                                    {"web": {"uri": "javascript:alert(1)", "title": "bad"}}]}}]}

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        real = urllib.request.urlopen
        urllib.request.urlopen = lambda req, timeout=0: R(json.dumps(body).encode())
        try:
            data, srcs = story.ask_gemini("k", "p")
        finally:
            urllib.request.urlopen = real
        self.assertEqual(data["headline"], "Calm day")
        self.assertEqual([s["name"] for s in srcs], ["reuters.com"])

    def test_orchard_build_rejects_thin_answers(self):
        import orchard
        nums = {"week_of": "2026-12-21", "friday": "2026-12-25", "spx_chg": 1.78, "spx_close": 7430.93, "rate": 5.04, "rate_start": 4.98}
        self.assertIsNone(orchard.build(nums, {"title": "x"}))
        good = {"title": "Frost lifted", "trees": [{"name": "A", "old": 1}, {"name": "B", "old": 0, "m": "bad"}],
                "steps": [{"text": "a", "fx": "rate"}, {"text": "b", "fx": "evil"}, {"text": "c"}]}
        o = orchard.build(nums, good)
        self.assertEqual(o["steps"][1]["fx"], "cloud")
        self.assertIsNone(o["trees"][1]["m"])
        self.assertEqual(o["spx_chg"], 1.78)
