import sys, unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analyses" / "trackers"))
import creator

DESC = """✅ Kalshi code MeetKevin: https://meetkevin.com/predict (sponsor) Get $25 when you make your first trade.
Is the bottom in? Jobs week, Fed hikes, Jensen's testimony and my bull checklist.
▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀
0:00 Is this the bottom?
8:54 How many hikes are priced in
📜 Not advice: Education and opinion only, not personalized financial advice. You are solely responsible.
📜 Paid promotions: Sponsors marked (Sponsor) above paid for promotion in this video."""

FEED = f"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"
 xmlns:media="http://search.yahoo.com/mrss/">
<entry><yt:videoId>new1</yt:videoId><title>SELL STOCKS NOW or buy</title><published>2026-12-02T16:30:00+00:00</published>
<media:group><media:description>{DESC}</media:description></media:group></entry>
<entry><yt:videoId>live1</yt:videoId><title>The Stock Market &amp; Jensen.</title><published>2026-12-02T12:00:00+00:00</published>
<media:group><media:description>📜 Not advice.</media:description></media:group></entry>
<entry><yt:videoId>old1</yt:videoId><title>Old</title><published>2026-11-20T12:00:00+00:00</published>
<media:group><media:description></media:description></media:group></entry></feed>"""


class CreatorTest(unittest.TestCase):
    def test_description_split(self):
        s, ch, sp = creator.parse_description(DESC)
        self.assertEqual(s, ["Is the bottom in? Jobs week, Fed hikes, Jensen's testimony and my bull checklist."])
        self.assertEqual(ch, ["Is this the bottom?", "How many hikes are priced in"])
        self.assertEqual(sp, ["Kalshi"])

    def test_feed_window_order_and_flags(self):
        since = datetime(2026, 12, 1, tzinfo=timezone.utc)
        v = creator.parse_feed(FEED, "Meet Kevin", since)
        self.assertEqual([x["video_id"] for x in v], ["live1", "new1"])
        self.assertTrue(v[0]["text_only"])
        self.assertEqual(v[0]["tickers"], ["NVDA"])
        self.assertIn("FED", v[1]["tickers"])
        self.assertEqual(v[1]["url"], "https://youtu.be/new1")


if __name__ == "__main__":
    unittest.main()
