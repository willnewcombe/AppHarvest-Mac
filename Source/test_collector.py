"""Regression coverage for the v0.3 collector using synthetic local reports."""

import datetime as dt
import io
import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from harvest import Apple, Archive, Pause, Problem, plan


class TestCollector(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.api = Mock()
        self.api.c = {"issuer": "test-team"}
        self.archive = Archive(self.root, self.api)
        self.addCleanup(self.archive.db.close)
        self.output = io.StringIO()
        capture = redirect_stdout(self.output)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)
        self.d = dt.date(2026, 12, 21)
        self.jobs = [q for q in plan(self.d) if q["reportType"] == "SALES"]
        self.years = [q for q in self.jobs if q["frequency"] == "YEARLY"]

    def test_retention_windows(self):
        self.assertEqual(
            Counter(q["frequency"] for q in self.jobs),
            {"DAILY": 365, "WEEKLY": 52, "MONTHLY": 12, "YEARLY": 10},
        )
        self.assertEqual(self.jobs[0]["reportDate"], "2025-12-21")
        self.assertEqual(self.years[0]["reportDate"], "2016")

    def test_failed_year_does_not_block_subsequent_years(self):
        group = "sales/v/SALES/SUMMARY/1_0/YEARLY"
        self.archive.mark(group, "Remaining dates skipped after 500")
        self.api.call.side_effect = [
            Problem("404 missing"),
            Problem("500 retry later"),
        ] + [b"Units\n1"] * 8
        self.archive.reports("v", "sales", self.years)
        self.assertEqual(self.api.call.call_count, 10)
        self.assertEqual(self.archive.count, 8)
        self.assertEqual(self.archive.issues, [(group + "/2017", "500 retry later")])
        self.assertIsNone(
            self.archive.db.execute(
                "select 1 from status where k=?", (group,)
            ).fetchone()
        )
        self.api.call.side_effect = [b"Units\n3"]
        self.archive.reports("v", "sales", self.years)
        self.assertEqual(self.api.call.call_count, 11)
        self.assertEqual(self.api.call.call_args.args[1]["filter[reportDate]"], "2017")
        self.assertTrue(self.archive.exists(group + "/2017"))

    def test_rate_limit_keeps_precursor_files(self):
        self.api.call.side_effect = [b"Units\n1", Pause("Rate limit")]
        with self.assertRaises(Pause):
            self.archive.reports("v", "sales", self.years)
        self.assertEqual(self.archive.count, 1)

    def test_expiry_is_not_a_warning(self):
        self.api.call.side_effect = [Problem("410 GONE_ERROR"), b"Units\n1"]
        for _ in range(2):
            self.archive.reports("v", "sales", self.years[:2])
        self.assertEqual(self.api.call.call_count, 2)
        self.assertEqual(self.archive.issues, [])

    def test_http_guard(self):
        api = Apple({}, "", read_only=True)
        api.session.request = Mock()
        with self.assertRaises(Problem):
            api.call("/v1/analyticsReportRequests", data={"data": {}})
        api.session.request.assert_not_called()

    def test_read_only_quick_uses_cached_apps_and_gets_finance(self):
        self.archive.db.execute("create table team(issuer text)")
        self.archive.db.execute("insert into team values('test-team')")
        self.archive.save(
            "apps",
            json.dumps(
                [{"data": [{"id": "42", "attributes": {"name": "Sample App"}}]}]
            ).encode(),
            kind="catalog",
            app="",
            name="apps",
        )
        self.api.items.side_effect = [
            Problem("403 No apps"),
            [{"id": "123", "attributes": {"accessType": "ONGOING"}}],
            [],
        ]
        self.api.call.return_value = b"Units\n1"
        self.archive.quick = True
        self.archive.read_only = True
        with (
            patch("harvest.plan", return_value=self.jobs[:1]),
            patch("harvest.today", return_value=self.d),
        ):
            self.archive.run(["v"])
        self.assertEqual(self.api.call.call_count, 1 + 13 * 2)
        self.assertEqual(
            self.api.items.call_args.args[0], "/v1/analyticsReportRequests/123/reports"
        )
        self.assertEqual(
            self.api.call.call_args_list[1].args[1]["filter[reportDate]"], "2026-12"
        )
        self.assertEqual(
            self.api.call.call_args_list[-1].args[1]["filter[reportDate]"], "2025-12"
        )
        self.assertTrue(
            all("data" not in c.kwargs for c in self.api.call.call_args_list)
        )
        self.api.pages.assert_not_called()

    def test_analytics_resumes_when_raw_file_removed(self):
        self.archive.read_only = True
        self.api.items.side_effect = [
            [{"id": "A", "attributes": {"accessType": "ONGOING"}}],
            [{"id": "B", "attributes": {"name": "Sample"}}],
            [{"id": "C", "attributes": {"processingDate": "2026-01-01"}}],
            [{"id": "D", "attributes": {"url": "https://sample/report"}}],
        ] * 2
        self.api.call.return_value = b"Date\tUnits\n2026-01-01\t2"
        self.archive.analytics("42")
        self.assertEqual(self.api.call.call_count, 1)
        next((self.root / "Raw").glob("*/*")).unlink()
        self.archive.analytics("42")
        self.assertEqual(self.api.call.call_count, 2)
        self.assertTrue(
            all(c.kwargs == {"download": True} for c in self.api.call.call_args_list)
        )
        self.assertIn("1 report types for 42", self.output.getvalue())


if __name__ == "__main__":
    unittest.main()
