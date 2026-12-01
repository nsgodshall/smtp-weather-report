import unittest
from datetime import date, datetime, timedelta, timezone
from email import message_from_bytes
from unittest import mock
from zoneinfo import ZoneInfo

import climate
import mailer
import main
import nws
import report

TZ = ZoneInfo("America/Los_Angeles")
UTC = timezone.utc


class Nws(unittest.TestCase):
    layer = {"values": [{"validTime": "2026-12-01T12:00:00+00:00/PT6H", "value": 25.4},
                        {"validTime": "2026-12-01T18:00:00+00:00/P1DT6H", "value": 0}]}

    def test_rain_is_prorated(self):
        t = datetime(2026, 12, 1, 12, tzinfo=UTC)
        self.assertAlmostEqual(nws.rain_inches(self.layer, t, t + timedelta(hours=3)), 0.5)
        self.assertAlmostEqual(nws.rain_inches(self.layer, t, t + timedelta(hours=12)), 1.0)

    def test_rain_outside_the_data_is_missing_not_zero(self):
        t = datetime(2027, 1, 1, tzinfo=UTC)
        self.assertIsNone(nws.rain_inches(self.layer, t, t + timedelta(hours=1)))

class Climate(unittest.TestCase):
    def test_missing_years_are_skipped(self):
        """The old script crashed here: 1980 has no high for Nov 30, and no email went out."""
        rows = [["1979-11-30", "86", "42", "0.00"], ["1980-11-30", "M", "M", "0.20"], ["1981-11-30", "60", "50", "T"],
                ["1981-12-01", "99", "1", "9.00"], ["2026-11-30", "110", "0", "5.00"]]
        r = climate.records(rows, date(2026, 11, 30))
        self.assertEqual(r["record_high"], (86.0, 1979))
        self.assertEqual(r["record_low"], (42.0, 1979))
        self.assertEqual(r["record_rain"], (0.2, 1980))

    def test_all_missing(self):
        r = climate.records([["1980-11-30", "M", "M", "M"]], date(2026, 11, 30))
        self.assertIsNone(r["record_high"])

    def test_flags(self):
        self.assertEqual([climate.number(x) for x in ("M", "T", "0.12A", "71")], [None, 0.0, 0.12, 71.0])


class Report(unittest.TestCase):
    now = datetime(2026, 12, 1, 5, tzinfo=TZ)

    def test_5am_skips_the_overnight_period(self):
        p = lambda start, day, t: {"startTime": start, "isDaytime": day, "temperature": t}
        fc = {"periods": [p("2026-12-01T05:00:00-08:00", False, 44), p("2026-12-01T06:00:00-08:00", True, 62),
                          p("2026-12-01T18:00:00-08:00", False, 51)]}
        self.assertEqual(report.today_numbers(fc, [], self.now)[:2], (62, 51))

    def test_subject_says_when_alerts_are_unknown(self):
        n = (62, 51, 0, None)
        self.assertIn("ALERTS UNAVAILABLE", report.subject(self.now, n, None))
        self.assertEqual(report.subject(self.now, n, []), "Weather Tue 12/1: 62/51")

class Alerts(unittest.TestCase):
    def test_one_line_each(self):
        now = datetime(2026, 12, 1, 5, tzinfo=TZ)
        a = [{"event": "Flood Watch", "ends": "2026-12-01T22:00:00-08:00"}, {"event": "Wind Advisory", "expires": "2026-12-02T14:00:00-08:00"}]
        self.assertEqual(report.alert_lines(a, now, TZ), "FLOOD WATCH TIL 1000 PM\nWIND ADVISORY TIL 200 PM WED")


class Outage(unittest.TestCase):
    def test_everything_down_still_builds_an_email(self):
        with mock.patch("requests.Session.request", side_effect=OSError("down")), mock.patch("sys.stderr"):
            subject, parts, png = main.build("34", "-118", TZ, "BUR", datetime(2026, 12, 1, 5, tzinfo=TZ))
        self.assertIn("ALERTS UNAVAILABLE", subject)
        self.assertIsNone(png)
        text = mailer.to_text(parts)
        self.assertIn("ALERT STATUS UNAVAILABLE", text)
        self.assertNotIn("NO ALERTS", text)
        mailer.build(subject, parts, png, "a@example.com", "b@example.com").as_bytes()

    def test_place_overrides_the_heading(self):
        with mock.patch("requests.Session.request", side_effect=OSError("down")), mock.patch("sys.stderr"):
            parts = main.build("34", "-118", TZ, "BUR", datetime(2026, 12, 1, 5, tzinfo=TZ), place="Somewhere CA")[1]
        self.assertTrue(parts[0][1].startswith("SOMEWHERE CA  500 AM"))

    def test_email_has_text_html_and_inline_chart(self):
        msg = mailer.build("s", [("text", "a < b"), ("chart", "")], b"\x89PNG", "a@example.com", "b@example.com")
        m = message_from_bytes(msg.as_bytes())
        self.assertEqual([x.get_content_type() for x in m.walk() if not x.is_multipart()], ["text/plain", "text/html", "image/png"])
        self.assertIn("a &lt; b", [x for x in m.walk() if x.get_content_type() == "text/html"][0].get_payload(decode=True).decode())
        self.assertEqual([x["Content-ID"] for x in m.walk() if x.get_content_type() == "image/png"], ["<chart>"])


if __name__ == "__main__":
    unittest.main()
