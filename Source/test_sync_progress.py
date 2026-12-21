"""Offline tests of progress, interruption and narrowed sync modes."""

import contextlib
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import harvest
from sync_progress import SyncProgress, read_last_sync, read_progress

APPS = [{"id": str(i), "attributes": {"name": f"Example {i}"}} for i in (1, 2)]
SALES = [
    {
        "reportType": kind,
        "reportSubType": "SUMMARY",
        "version": "1_0",
        "frequency": "DAILY",
        "reportDate": "2026-01-01",
    }
    for kind in ("SALES", "SUBSCRIPTION")
]


def stages(run):
    return {s["id"]: s for s in run["stages"]}


class SyncProgressTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        old_mask = os.umask(0o077)
        self.addCleanup(os.umask, old_mask)
        self.base = Path(folder.name)
        self.root = self.base / "Data"
        self.path = self.base / "SyncProgress.json"
        self.api = Mock(read_only=True, c={"issuer": "test-team"})
        self.api.items.side_effect = lambda path: APPS if path == "/v1/apps" else []
        self.api.call.return_value = b"Units\n1\n"
        self.api.pages.return_value = [{"data": []}]

    def run_sync(self, *args, fail_export=None):
        with (
            patch.multiple(harvest, BASE=self.base, ROOT=self.root),
            patch("sys.argv", ["harvest.py", *args]),
            patch(
                "harvest.setup",
                return_value=({"vendors": ["private-1", "private-2"]}, "never-log"),
            ),
            patch("harvest.Apple", return_value=self.api) as apple,
            patch("harvest.plan", return_value=SALES) as plan,
            patch("harvest.months", return_value=["2026-01"]),
            patch("harvest.export", side_effect=fail_export),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            harvest.main()
            self.output = output.getvalue()
            if "--analytics-only" in args:
                self.assertTrue(apple.call_args.kwargs["read_only"])
                plan.assert_not_called()
        return read_progress(self.base, False)

    def test_full_all_vendors_and_cached_checks(self):
        run = self.run_sync("--read-only")
        self.assertEqual(run["state"], "finished")
        self.assertEqual(
            list(stages(run)),
            [
                "discover",
                "sales",
                "analytics",
                "finance",
                "catalogue",
                "specialist",
                "export",
            ],
        )
        for step in run["stages"]:
            self.assertEqual(step["state"], "done")
            self.assertEqual(step["done"], step["total"])
            self.assertGreaterEqual(step["ended"], step["started"])
        self.assertEqual(run["appOrder"], ["1", "2"])
        self.assertEqual(stages(run)["sales"]["done"], 2)
        self.assertEqual(stages(run)["finance"]["done"], 4)
        self.assertEqual(stages(run)["analytics"]["done"], 2)
        self.assertEqual(stages(run)["specialist"]["done"], 2)
        self.assertEqual(run["saved"], sum(s["saved"] for s in run["stages"]))
        self.assertNotIn("private-", self.path.read_text())
        self.assertNotIn("never-log", self.path.read_text())
        cached = self.run_sync("--quick", "--read-only")
        self.assertEqual(stages(cached)["sales"]["cached"], 2)
        self.assertEqual(stages(cached)["finance"]["cached"], 4)
        self.assertNotIn("catalogue", stages(cached))
        self.assertNotIn("specialist", stages(cached))
        self.assertEqual(cached, read_last_sync(self.base))
        self.assertEqual(self.run_sync("--export")["mode"], "export")
        self.assertEqual(cached, read_last_sync(self.base))

    def test_analytics_always_read_only_and_clears_only_its_own_warning(self):
        self.api.read_only = False
        self.api.items.side_effect = harvest.Pause("Rate limit")
        self.assertEqual(self.run_sync("--quick")["state"], "incomplete")
        self.assertEqual(self.run_sync("--analytics-only")["state"], "incomplete")
        self.api.items.side_effect = lambda path: APPS if path == "/v1/apps" else []
        run = self.run_sync("--analytics-only", "--quick")
        self.assertEqual(run["mode"], "analytics")
        self.assertTrue(run["readOnly"])
        self.assertEqual(list(stages(run)), ["discover", "analytics", "export"])
        self.assertEqual(stages(run)["analytics"]["done"], 2)
        self.api.call.assert_not_called()
        self.api.pages.assert_not_called()
        with sqlite3.connect(self.root / "Index.sqlite") as con:
            self.assertEqual(
                con.execute("select k from status where k like 'sync%'").fetchall(),
                [("sync",)],
            )
        self.run_sync("--quick", "--read-only")
        with sqlite3.connect(self.root / "Index.sqlite") as con:
            self.assertFalse(
                con.execute("select k from status where k like 'sync%'").fetchall()
            )

    def test_pause_and_stop_preserve_incomplete_work_but_finish_export(self):
        for exc, expected in [
            (harvest.Pause("Rate limit"), "incomplete"),
            (KeyboardInterrupt(), "stopped"),
        ]:
            self.api.call.side_effect = exc
            run = self.run_sync("--quick", "--read-only")
            self.assertEqual(run["state"], expected)
            self.assertEqual(stages(run)["sales"]["state"], expected)
            self.assertEqual(stages(run)["sales"]["done"], 0)
            self.assertEqual(stages(run)["analytics"]["state"], "skipped")
            self.assertEqual(stages(run)["export"]["state"], "done")

    def test_export_failure_and_credentials_failure_have_safe_messages(self):
        with self.assertRaises(OSError):
            self.run_sync("--export", fail_export=OSError("some private path"))
        run = read_progress(self.base, False)
        self.assertEqual(run["state"], "failed")
        self.assertEqual(stages(run)["export"]["state"], "failed")
        self.assertNotIn("private", run["note"])
        self.api.items.side_effect = SystemExit("Sensitive data")
        with self.assertRaises(SystemExit):
            self.run_sync("--quick", "--read-only")
        self.assertNotIn("Sensitive data", self.path.read_text())
        self.assertEqual(read_last_sync(self.base)["state"], "failed")

    def test_export_retains_partial_reason_without_api_details(self):
        self.api.items.side_effect = harvest.Problem(
            "422 invalid private-1 https://example.com/secret"
        )

        def inspect_export(*args, **kwargs):
            live = read_progress(self.base, True)
            self.assertEqual(live["phase"], "export")
            self.assertEqual(stages(live)["discover"]["state"], "incomplete")
            self.assertIn("422", live["note"])
            self.assertIn("Sync centre", live["note"])
            self.assertNotIn("secret", self.path.read_text())

        result = self.run_sync("--quick", "--read-only", fail_export=inspect_export)
        self.assertEqual(result["state"], "incomplete")
        self.assertIn("422", self.output)
        self.assertNotIn("private-1", self.output)
        self.assertNotIn("secret", self.output)
        self.assertNotIn("private-1", self.path.read_text())

    def test_export_exposes_all_summary_phases(self):
        tracker = SyncProgress(self.base, "export", True)
        archive = harvest.Archive(self.root, None)
        self.addCleanup(archive.db.close)
        phases = []

        def changed(label):
            tracker.activity(label)
            phases.append(read_progress(self.base, True)["detail"])

        harvest.export(self.root, archive.db, progress=changed)
        self.assertIn("Building the local database", phases)
        self.assertEqual(len([s for s in phases if s.startswith("Writing ")]), 7)
        self.assertIn("Saving the database and share files", phases)

    def test_unavailable_and_expired_are_separate_from_issues(self):
        self.api.call.side_effect = [
            harvest.Problem("410 expired"),
            harvest.Problem("404 missing"),
        ] + [b"Units\n1\n"] * 4
        run = self.run_sync("--quick", "--read-only")
        stage = stages(run)["sales"]
        self.assertEqual(
            (stage["done"], stage["issues"], stage["expired"], stage["unavailable"]),
            (2, 0, 1, 1),
        )
        repeated = self.run_sync("--quick", "--read-only")
        self.assertEqual(stages(repeated)["sales"]["skipped"], 2)
        self.assertEqual(self.api.call.call_count, 6)

    def test_retry_details_are_live_and_cleared(self):
        tracker = SyncProgress(self.base, "quick", True)
        tracker.begin("analytics", "Checking")
        tracker.activity("Report https://example.test/token", APPS[0])
        apple = harvest.Apple({}, "", read_only=True, tracker=tracker)
        apple.exp = int(time.time()) + 900
        apple.token = "never-log"
        retry = MagicMock(status_code=429, headers={"Retry-After": "15"})
        success = MagicMock(status_code=200)
        success.json.return_value = {"data": []}
        apple.session.request = Mock(side_effect=[retry, success])

        def wait(delay):
            run = read_progress(self.base, True, os.getpid())
            self.assertEqual(run["appName"], "Example 1")
            self.assertEqual(run["retry"]["status"], "429")
            self.assertEqual(run["retry"]["attempt"], 1)
            self.assertAlmostEqual(run["retry"]["until"], time.time() + delay, delta=1)
            self.assertNotIn("token", self.path.read_text())
            self.assertNotIn("never-log", self.path.read_text())

        with (
            patch("harvest.time.sleep", side_effect=wait),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(apple.call("/v1/apps"), {"data": []})
        self.assertIsNone(read_progress(self.base, True)["retry"])

    def test_crash_and_foreign_process_are_not_live_jobs(self):
        tracker = SyncProgress(self.base, "full", False)
        self.assertIsNone(read_progress(self.base, True, os.getpid() + 1))
        self.assertIn("requests", stages(read_progress(self.base, True)))
        with patch("sync_progress.os.kill", side_effect=ProcessLookupError):
            self.assertIsNone(read_progress(self.base, True))
        interrupted = read_progress(self.base, False)
        self.assertEqual(interrupted["state"], "failed")
        self.assertEqual(stages(interrupted)["discover"]["state"], "failed")
        self.assertEqual(stages(interrupted)["requests"]["state"], "skipped")
        self.run_sync("--export")
        self.assertEqual(read_last_sync(self.base), interrupted)
        self.assertIsNone(read_progress(self.base, True))
        self.assertFalse(tracker.data["ended"])

    def test_missing_invalid_or_unwritable_progress_is_nonfatal(self):
        self.assertIsNone(read_progress(self.base, False))
        for data in ("{", "[]", '{"schema":1}', "null"):
            self.path.write_text(data)
            self.assertIsNone(read_progress(self.base, False))
        with patch("sync_progress.tempfile.NamedTemporaryFile", side_effect=OSError):
            self.assertIsNone(self.run_sync("--quick", "--read-only"))
            self.assertGreater(self.api.call.call_count, 0)

    def test_throttled_file_reflects_latest_detail_on_flush(self):
        t = SyncProgress(self.base, "quick", True)
        with patch("sync_progress.time.monotonic", return_value=t.written + 0.1):
            t.activity("Latest detail")
            t.count("saved")
            self.assertNotEqual(
                json.loads(self.path.read_text())["detail"], "Latest detail"
            )
        with patch("sync_progress.time.monotonic", return_value=t.written + 1):
            t.flush()
        self.assertEqual(read_progress(self.base, True)["detail"], "Latest detail")
        self.assertEqual(read_progress(self.base, True)["saved"], 1)
