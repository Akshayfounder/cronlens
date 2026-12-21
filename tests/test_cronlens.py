"""Tests for cronlens. Run with: python3 -m unittest discover -s tests"""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cronlens  # noqa: E402

NY = ZoneInfo("America/New_York")
KOLKATA = ZoneInfo("Asia/Kolkata")


def nexts(expression, start, tz=NY, count=5, both=False):
    spec = cronlens.parse(expression)
    return cronlens.upcoming(spec, datetime.fromisoformat(start).replace(tzinfo=tz), tz, count, both)


class Parsing(unittest.TestCase):
    def test_every_field_wildcard(self):
        spec = cronlens.parse("* * * * *")
        self.assertEqual(len(spec["minute"]), 60)
        self.assertEqual(len(spec["hour"]), 24)
        self.assertEqual(len(spec["day"]), 31)
        self.assertEqual(len(spec["month"]), 12)
        self.assertEqual(len(spec["weekday"]), 7)

    def test_steps(self):
        self.assertEqual(cronlens.parse("*/15 * * * *")["minute"], {0, 15, 30, 45})
        self.assertEqual(cronlens.parse("5/20 * * * *")["minute"], {5, 25, 45})
        self.assertEqual(cronlens.parse("0 0-6/2 * * *")["hour"], {0, 2, 4, 6})

    def test_ranges_lists_and_names(self):
        spec = cronlens.parse("0 9-11,15 1,15 jan-mar mon,wed")
        self.assertEqual(spec["hour"], {9, 10, 11, 15})
        self.assertEqual(spec["day"], {1, 15})
        self.assertEqual(spec["month"], {1, 2, 3})
        self.assertEqual(spec["weekday"], {1, 3})

    def test_sunday_can_be_seven(self):
        self.assertEqual(cronlens.parse("0 0 * * 7")["weekday"], {0})

    def test_macros(self):
        self.assertEqual(cronlens.parse("@daily")["hour"], {0})
        self.assertEqual(cronlens.parse("@weekly")["weekday"], {0})
        self.assertEqual(cronlens.parse("@hourly")["minute"], {0})

    def test_star_flags(self):
        spec = cronlens.parse("0 0 1 * *")
        self.assertFalse(spec["day_star"])
        self.assertTrue(spec["weekday_star"])

    def test_rejects_wrong_field_count(self):
        for expression in ("", "   ", "* * *", "* * * * * *"):
            with self.assertRaises(ValueError):
                cronlens.parse(expression)

    def test_rejects_out_of_range(self):
        for expression in ("60 * * * *", "* 24 * * *", "* * 0 * *", "* * 32 * *",
                           "* * * 13 *", "* * * * 8"):
            with self.assertRaises(ValueError):
                cronlens.parse(expression)

    def test_rejects_bad_syntax(self):
        for expression in ("*/0 * * * *", "5-1 * * * *", "a * * * *", "1,,2 * * * *",
                           "-5 * * * *", "*/ * * * *", "1-2-3 * * * *"):
            with self.assertRaises(ValueError):
                cronlens.parse(expression)


class Matching(unittest.TestCase):
    def test_day_of_month_and_weekday_are_ored_when_both_restricted(self):
        fires = cronlens.window(cronlens.parse("0 0 1 * 1"),
                                datetime(2027, 2, 1, tzinfo=timezone.utc),
                                datetime(2027, 2, 9, tzinfo=timezone.utc), timezone.utc)
        self.assertEqual([f.day for f in fires], [1, 8])
        self.assertEqual([f.weekday() for f in fires], [0, 0])

    def test_day_of_month_only_when_weekday_is_star(self):
        fires = cronlens.window(cronlens.parse("0 0 1 * *"),
                                datetime(2027, 2, 1, tzinfo=timezone.utc),
                                datetime(2027, 2, 9, tzinfo=timezone.utc), timezone.utc)
        self.assertEqual(len(fires), 1)

    def test_weekday_only_when_day_of_month_is_star(self):
        fires = cronlens.window(cronlens.parse("0 0 * * 1"),
                                datetime(2027, 2, 1, tzinfo=timezone.utc),
                                datetime(2027, 2, 9, tzinfo=timezone.utc), timezone.utc)
        self.assertEqual([f.day for f in fires], [1, 8])


class DaylightSaving(unittest.TestCase):
    def test_missing_hour_is_skipped_not_shifted(self):
        fires = nexts("30 2 * * *", "2027-03-13T00:00", count=2)
        self.assertEqual([f.strftime("%Y-%m-%d %H:%M %Z") for f in fires],
                         ["2027-03-13 02:30 EST", "2027-03-15 02:30 EDT"])

    def test_the_fourteenth_is_the_day_that_has_no_half_past_two(self):
        fires = nexts("30 2 * * *", "2027-03-13T12:00", count=1)
        self.assertEqual(fires[0].date().isoformat(), "2027-03-15")
        self.assertEqual(fires[0].strftime("%Z"), "EDT")

    def test_repeated_hour_fires_once_by_default(self):
        fires = nexts("30 1 * * *", "2026-10-31T12:00", count=2)
        self.assertEqual([f.utcoffset().total_seconds() for f in fires], [-4 * 3600, -5 * 3600])

    def test_repeated_hour_fires_twice_with_both(self):
        fires = nexts("30 1 * * *", "2026-10-31T12:00", count=3, both=True)
        self.assertEqual(fires[0].isoformat(), "2026-11-01T01:30:00-04:00")
        self.assertEqual(fires[1].isoformat(), "2026-11-01T01:30:00-05:00")

    def test_no_zone_shift_for_a_fixed_offset_zone(self):
        fires = nexts("30 2 * * *", "2027-03-13T12:00", tz=KOLKATA, count=2)
        self.assertEqual([f.day for f in fires], [14, 15])


class Schedules(unittest.TestCase):
    def test_leap_day_only_in_leap_years(self):
        fires = nexts("0 0 29 2 *", "2026-03-01T00:00", tz=timezone.utc, count=2)
        self.assertEqual([f.year for f in fires], [2028, 2032])

    def test_impossible_date_never_fires(self):
        self.assertEqual(nexts("0 0 30 2 *", "2026-01-01T00:00", tz=timezone.utc), [])

    def test_window_is_half_open(self):
        spec = cronlens.parse("0 0 * * *")
        fires = cronlens.window(spec, datetime(2027, 1, 1, tzinfo=timezone.utc),
                                datetime(2027, 1, 4, tzinfo=timezone.utc), timezone.utc)
        self.assertEqual([f.day for f in fires], [1, 2, 3])

    def test_start_is_exclusive_for_next(self):
        spec = cronlens.parse("0 0 * * *")
        fires = cronlens.upcoming(spec, datetime(2027, 1, 1, tzinfo=timezone.utc), timezone.utc, 1)
        self.assertEqual(fires[0].day, 2)


class LastDayAndNthWeekday(unittest.TestCase):
    def test_last_day_follows_the_month(self):
        fires = nexts("0 9 L * *", "2027-02-01T00:00", tz=timezone.utc, count=3)
        self.assertEqual([f.date().isoformat() for f in fires],
                         ["2027-02-28", "2027-03-31", "2027-04-30"])

    def test_last_day_and_a_numbered_day_together(self):
        fires = nexts("0 9 1,L * *", "2027-02-01T00:00", tz=timezone.utc, count=3)
        self.assertEqual([f.date().isoformat() for f in fires],
                         ["2027-02-01", "2027-02-28", "2027-03-01"])

    def test_nth_weekday(self):
        fires = nexts("0 9 * * 5#3", "2027-01-01T00:00", tz=timezone.utc, count=3)
        self.assertEqual([f.date().isoformat() for f in fires],
                         ["2027-01-15", "2027-02-19", "2027-03-19"])

    def test_nth_weekday_with_a_star_day_field_is_still_restricted(self):
        fires = nexts("* * * * 5#3", "2027-01-01T00:00", tz=timezone.utc, count=1)
        self.assertEqual(fires[0].date().isoformat(), "2027-01-15")

    def test_a_fifth_weekday_that_does_not_happen_is_skipped(self):
        fires = nexts("0 9 * * 5#5", "2027-02-01T00:00", tz=timezone.utc, count=1)
        self.assertEqual(fires[0].date().isoformat(), "2027-04-30")

    def test_bad_nth_is_refused(self):
        for expression in ("0 0 * * 5#0", "0 0 * * 5#6", "0 0 * * 5#x", "0 0 * * #3"):
            with self.assertRaises(ValueError):
                cronlens.parse(expression)

    def test_explains_last_day_and_nth(self):
        self.assertIn("last day of the month", cronlens.explain(cronlens.parse("0 9 L * *")))
        self.assertIn("third Friday", cronlens.explain(cronlens.parse("0 9 * * 5#3")))


class Explaining(unittest.TestCase):
    def test_workday_morning(self):
        self.assertEqual(cronlens.explain(cronlens.parse("30 9 * * 1-5")),
                         "at 09:30 on Monday, Tuesday, Wednesday, Thursday and Friday.")

    def test_every_minute(self):
        self.assertEqual(cronlens.explain(cronlens.parse("* * * * *")), "every minute every day.")

    def test_month_and_day(self):
        text = cronlens.explain(cronlens.parse("0 6 1 6 *"))
        self.assertIn("June", text)
        self.assertIn("day 1", text)

    def test_or_when_both_day_fields_are_restricted(self):
        self.assertIn(" or ", cronlens.explain(cronlens.parse("0 0 1 * 1")))

    def test_long_lists_are_summarised(self):
        self.assertIn("values", cronlens.explain(cronlens.parse("0,5,10,15,20,25,30,35,40 3 * * *")))


class CommandLine(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cronlens.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_next_json(self):
        code, out, _ = self.run_cli("next", "30 9 * * *", "--from", "2027-01-01T00:00",
                                    "--tz", "Asia/Kolkata", "-n", "2", "--json")
        self.assertEqual(code, 0)
        rows = json.loads(out)
        self.assertEqual(rows[0]["local"], "2027-01-01T09:30:00+05:30")
        self.assertEqual(rows[0]["utc"], "2027-01-01T04:00:00+00:00")

    def test_naive_from_is_read_in_the_given_zone(self):
        code, out, _ = self.run_cli("next", "0 12 * * *", "--from", "2027-01-01T11:00", "--tz", "Asia/Kolkata")
        self.assertEqual(code, 0)
        self.assertIn("2027-01-01 12:00 IST", out)

    def test_offset_from_is_respected(self):
        code, out, _ = self.run_cli("next", "0 12 * * *", "--from", "2027-01-01T03:00+00:00", "--tz", "Asia/Kolkata")
        self.assertEqual(code, 0)
        self.assertIn("2027-01-01 12:00 IST", out)

    def test_bad_expression_exits_two(self):
        code, _, err = self.run_cli("next", "nope", "--from", "2027-01-01T00:00")
        self.assertEqual(code, 2)
        self.assertIn("cronlens:", err)

    def test_unknown_zone_exits_two(self):
        code, _, err = self.run_cli("next", "0 0 * * *", "--tz", "Mars/Olympus")
        self.assertEqual(code, 2)
        self.assertIn("cronlens:", err)

    def test_bad_from_exits_two(self):
        code, _, _ = self.run_cli("next", "0 0 * * *", "--from", "yesterday")
        self.assertEqual(code, 2)

    def test_impossible_schedule_exits_one(self):
        code, _, err = self.run_cli("next", "0 0 30 2 *", "--from", "2027-01-01T00:00")
        self.assertEqual(code, 1)
        self.assertIn("no fire times", err)

    def test_zero_count_is_refused(self):
        code, _, _ = self.run_cli("next", "0 0 * * *", "-n", "0")
        self.assertEqual(code, 2)

    def test_due_lists_the_window(self):
        code, out, _ = self.run_cli("due", "0 0 * * *", "--from", "2027-01-01T00:00",
                                    "--to", "2027-01-04T00:00", "--tz", "UTC")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 3)

    def test_explain_command(self):
        code, out, _ = self.run_cli("explain", "0 0 * * *")
        self.assertEqual(code, 0)
        self.assertIn("every day", out)


if __name__ == "__main__":
    unittest.main()
