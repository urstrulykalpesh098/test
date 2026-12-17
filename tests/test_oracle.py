"""Tests for God's Eye v2 (oracle), the tracker mirror fallback and the desk review studies."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analyses.godseye import oracle  # noqa: E402
from analyses.trackers import bundle  # noqa: E402


class OracleTest(unittest.TestCase):
    def test_solve(self):
        x = oracle.solve([[2.0, 1.0], [1.0, 3.0]], [3.0, 5.0])
        self.assertAlmostEqual(x[0], 0.8)
        self.assertAlmostEqual(x[1], 1.4)
        self.assertIsNone(oracle.solve([[1.0, 2.0], [2.0, 4.0]], [1.0, 2.0]))

    def test_vix_formula_monotone(self):
        self.assertLess(oracle.vix_formula(12), oracle.vix_formula(30))
        self.assertLessEqual(oracle.vix_formula(80), 1.0)

    def test_build_today(self):
        d = oracle.build(with_backtest=False, prev={"backtest": None})
        for k in ("state", "weather", "analogs", "fan", "shocks", "history"):
            self.assertIn(k, d)
        self.assertEqual(len(d["state"]), len(oracle.FEATS))
        w = d["weather"]
        self.assertTrue(0 <= w["vix30"] <= 1 and 0 <= w["dd5"] <= 1)
        b = d["fan"]["bands"]["spx"]
        self.assertEqual(len(b), oracle.H)
        self.assertTrue(all(r == sorted(r) for r in b))
        small = oracle.latest_doc(d)
        self.assertLess(len(json.dumps(small)), 40000)
        S = d["shocks"]
        n = len(S["keys"])
        for reg in S["regimes"].values():
            self.assertEqual(len(reg["cov"]), n)


class FallbackTest(unittest.TestCase):
    def test_bundles_carry_fallback(self):
        for f in ("credit.py", "policy.py", "auctions.py", "canada.py", "vixterm.py", "flows.py"):
            src = bundle.bundle(f)
            self.assertIn("def mirror_fallback", src)
            self.assertIn('if not mirror_fallback("%s"' % f[:-3], src)
            compile(src, f, "exec")

    def test_fallback_writes_mirror_when_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            mirror = Path(td) / "credit_desk.json"
            mirror.write_text(json.dumps({"meta_credit": {"x": 1}, "day_credit": {"y": 2}, "mirror_built_utc": "2026-12-10T23:20Z"}))
            src = bundle.bundle("credit.py").replace('MIRROR_LOCAL = ["/tmp/eye/analyses/output/hub/mirror/{name}_desk.json"]',
                                                     f'MIRROR_LOCAL = ["{td}/{{name}}_desk.json"]')
            src = src.replace('mirror_fallback("credit", "https://fred.stlouisfed.org/")', 'mirror_fallback("credit", "http://127.0.0.1:9/")')
            sp = Path(td) / "credit.py"
            sp.write_text(src)
            out = Path(td) / "out.json"
            p = subprocess.run([sys.executable, str(sp), "--desk", str(out), "--date", "2026-12-10"], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            d = json.loads(out.read_text())
            self.assertTrue(d["meta_credit"]["mirror"])
            self.assertEqual(d["day_credit"]["y"], 2)


class StudiesTest(unittest.TestCase):
    def test_desk_review(self):
        from analyses.studies import desk_review
        r = desk_review.run()
        self.assertGreater(r["n"], 100)
        self.assertLess(r["since_v29"]["brier"], r["before_v29"]["brier"])


if __name__ == "__main__":
    unittest.main()


class TestLearn(unittest.TestCase):
    def _doc(self, d="2026-12-08"):
        return {"as_of": d, "weather": {"spx": 7000, "vix": 20, "dd5": .2, "vix30": .15, "rv": 15, "q10": -5, "q90": 5,
                                        "base": {"dd5": .18, "vix30": .2, "up": .65}},
                "backtest": {"series": [{"d": f"2026-0{m}-01", "p": .1, "pb": .17, "y": 0, "rv": 12, "rvy": 12, "vix": 15,
                                         "p30": .05, "y30": 0, "pb30": .2, "q10": -4, "q90": 4, "ret": 1.0} for m in range(1, 10)],
                             "dd5_reliability_test": [{"lo": .15, "hi": .25, "said": .2, "happened": .21, "n": 100}],
                             "cover80_test": {"vix": .76}}}

    def test_update_grades_seeds_and_never_changes_rules(self):
        import tempfile
        from analyses.godseye import learn
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "log.json"
            rows = [{"d": "2026-12-08", "t": None}]
            out = learn.update(self._doc(), rows, path=path)
            self.assertEqual(out["record"]["replay"]["n"], 9)
            self.assertEqual(out["record"]["replay"]["range_held"], 1.0)
            self.assertEqual(out["record"]["live_pending"], 1)
            self.assertEqual(out["labels"]["dd5"]["n"], 100)
            self.assertIsNone(out["changes"])
            out = learn.update(self._doc("2026-12-09"), rows, path=path)
            self.assertEqual(out["changes"]["from"], "2026-12-08")
            for l in out["lessons"]:
                self.assertIn(l["proposal"]["status"], ("none", "awaiting Rk"))

    def test_judge_plain_words(self):
        from analyses.godseye import learn
        e = {"rv": 12, "lo": -4, "hi": 4, "dd5": .1, "vix30": .05,
             "graded": {"rv": 30, "ret": -7, "dd5": 1, "vix30": 1}}
        wrong, ok = learn.judge(e)
        self.assertEqual(len(wrong), 4)
        self.assertIn("2.5 times", wrong[0])


class StormCheckTest(unittest.TestCase):
    def test_synthetic(self):
        from analyses.godseye import stormcheck
        # 400 days: VIX 20 flat, spikes to 35 every 100 days; S&P drifts, one -3% day near the end
        s, v = {}, {}
        px = 100.0
        for i in range(400):
            d = f"{2000 + i // 336}-{1 + (i // 28) % 12:02d}-{1 + i % 28:02d}"
            px *= 0.97 if i == 397 else 1.001
            s[d], v[d] = px, (35.0 if i % 100 == 50 else 24.0)
        out = stormcheck.build(s, v)
        self.assertNotIn("error", out)
        self.assertEqual(out["cuts"][0]["label"], "Any day")
        for c in out["cuts"]:
            if c["n"]:
                self.assertTrue(0 <= c["rate"] <= 1)
                self.assertLessEqual(c["ci95"][0], c["rate"])
        self.assertTrue(any("2%+ drop" in c["label"] for c in out["cuts"]))

    def test_episodes_count_once(self):
        from analyses.godseye import stormcheck
        self.assertEqual(stormcheck._episodes([1, 2, 3, 30, 31, 60]), [1, 30, 60])
