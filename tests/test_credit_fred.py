"""credit.fred: curl agent, and fallback to the backbone's saved FRED history when FRED drops (11 Dec 2026)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analyses" / "trackers"))
import credit  # noqa: E402


def test_fred_falls_back_to_history(monkeypatch):
    def drop(*a, **k):
        raise ConnectionResetError("dropped")
    monkeypatch.setattr(credit, "get", drop)
    rows = credit.fred("BAMLH0A0HYM2")
    assert rows and all(isinstance(v, float) for _, v in rows[-5:])
    assert credit.fred("BAMLH0A0HYM2", start="2026-01-01")[0][0] >= "2026-01-01"


def test_fred_uses_curl_agent(monkeypatch):
    seen = {}
    def fake(url, timeout=40, tries=3, ua=None):
        seen["ua"] = ua
        return "observation_date,X\n2026-12-10,3.76\n"
    monkeypatch.setattr(credit, "get", fake)
    assert credit.fred("X") == [("2026-12-10", 3.76)]
    assert seen["ua"].startswith("curl/")
