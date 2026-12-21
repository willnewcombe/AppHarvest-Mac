import fcntl
import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import desktop
from harvest import Archive
from sync_progress import SyncProgress


class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "AppHarvest Data"
        self.base = self.home / "Library/Application Support/AppHarvest"
        self.base.mkdir(parents=True)
        self.job = Archive(self.root, None)
        self.addCleanup(self.job.db.close)
        self.job.save(
            "apps",
            json.dumps(
                [
                    {
                        "data": [
                            {
                                "id": "abc",
                                "attributes": {"name": "Tool", "sku": "SKU-1"},
                            }
                        ]
                    }
                ]
            ).encode(),
            kind="catalog",
            app="",
            name="apps",
        )
        self.k = "sales/vendor/SALES/SUMMARY/1_0/DAILY/2026-12-01"
        self.save("2")
        self.patch = patch.multiple(desktop, ROOT=self.root, BASE=self.base)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def save(self, units):
        data = (
            "Apple Identifier\tParent Identifier\tProduct Type Identifier\tUnits\tDeveloper Proceeds\tCurrency of Proceeds\n"
            f"abc\t\t1F\t{units}\t2.50\tGBP\n"
            "abc\t\t7\t9\t0\tGBP\n"
            "abc\t\t1F\t-1\t2.50\tGBP\n"
            "iap\tSKU-1\tIA1\t1\t4.00\tUSD\n"
            "abc\t\t3F\t1\t0\tGBP\n"
        )
        self.job.save(
            self.k,
            gzip.compress(data.encode()),
            kind="sales",
            name="SALES",
            vendor="vendor",
            frequency="DAILY",
            reportDate="2026-12-01",
        )

    def test_refresh_while_locked(self):
        m = desktop.Monitor()
        with (self.base / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            old = m.handle({"action": "init"})
            self.assertTrue(old["busy"])
            self.assertFalse(old["owned"])
            self.assertEqual(
                old["days"]["2026-12-01"]["abc"], dict(units=2, GBP=2.5, USD=4)
            )
            self.assertEqual(m.launch("full", True), "A sync is already running.")
            self.assertNotIn("days", m.snapshot())
            self.save("4")
            self.assertEqual(m.snapshot()["days"]["2026-12-01"]["abc"]["GBP"], 7.5)
        self.assertFalse(m.snapshot()["busy"])

    def test_pipe_and_export(self):
        env = dict(
            os.environ, HOME=str(self.home), PYTHONPATH=os.pathsep.join(sys.path)
        )
        script = Path(desktop.__file__)
        p = subprocess.run(
            [sys.executable, "-B", "-u", str(script)],
            env=env,
            input='{"action":"init"}\n{"action":"run","mode":"export"}\n',
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        res = list(map(json.loads, p.stdout.splitlines()))
        self.assertTrue(res[1]["owned"])
        self.assertTrue((self.root / "Portfolio.duckdb").is_file())
        self.assertTrue((self.root / "Share/Sales.csv").exists())

    def test_watch_reopen_distinguishes_queued_from_waiting(self):
        self.job.mark("abc/analytics/ONGOING", "OK")
        self.job.mark("abc/analytics/ONE_TIME_SNAPSHOT", "OK")
        self.job.mark("abc/analytics/early", "pending or unavailable")
        self.job.mark("abc/analytics/other", "pending or unavailable")
        self.job.mark("sales/v/SALES/SUMMARY/1_0/YEARLY/2017", "500 retry later")
        self.job.mark("sales/v/expired", "410 expired")
        self.job.mark("abc/other", "404 optional")
        with (self.base / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            tracker = SyncProgress(self.base, "quick", True)
            tracker.totals(app_order=["abc"], analytics=1, sales=15, finance=26)
            tracker.begin("sales", "Daily reports")
            tracker.count("done")
            tracker.retry("429", 1, 25)
            latest = desktop.Monitor().snapshot()
            self.assertFalse(latest["owned"])
            self.assertTrue(latest["busy"])
            self.assertEqual(latest["run"]["retry"]["status"], "429")
            self.assertEqual(latest["run"]["stages"][1]["done"], 1)
            self.assertEqual(latest["run"]["stages"][2]["state"], "waiting")
            self.assertEqual(latest["run"]["appOrder"], ["abc"])
            self.assertEqual(latest["pending"], 2)
            self.assertEqual(latest["analytics"]["counts"]["waiting"], 2)
            self.assertEqual(latest["warnings"], 1)
            self.assertEqual(latest["flags"]["groups"][0]["action"], "quick")
            self.assertEqual(latest["expired"], 1)
            self.assertEqual(latest["unavailable"], 1)
            tracker.begin("export", "Saving reports", previous="incomplete")
            tracker.finish("incomplete", "Retry later", exported=True)
        self.assertEqual(desktop.Monitor().snapshot()["run"]["state"], "incomplete")
        SyncProgress(self.base, "export", True).finish("finished")
        info = desktop.Monitor().snapshot()
        self.assertEqual(info["run"]["mode"], "export")
        self.assertEqual(info["lastSync"]["state"], "incomplete")

    def test_analytics_action_cannot_create_requests(self):
        (self.base / "account.json").write_text('{"key":"demo"}')
        monitor = desktop.Monitor()
        with (
            patch("desktop.subprocess.Popen") as spawn,
            patch("desktop.threading.Thread"),
        ):
            self.assertEqual(monitor.launch("analytics", False), "")
            self.assertEqual(
                spawn.call_args.args[0][-2:], ["--analytics-only", "--read-only"]
            )

    def test_status_details_exclude_download_urls(self):
        self.job.mark("abc/analytics/a", "403 https://example.invalid/secret")
        info = desktop.Monitor().snapshot()
        self.assertNotIn("example.invalid", json.dumps(info))

    def test_update_controls_and_restart_guard(self):
        monitor = desktop.Monitor()
        with patch.object(monitor, "updates") as manager:
            manager.snapshot.return_value = {"managed": True, "state": "checking"}
            message = {"action": "updateRestart"}
            self.assertIn("notice", monitor.handle(message))
            self.assertFalse(monitor.relaunch)
            self.assertEqual(
                monitor.handle({"action": "updateCheck"})["update"]["state"], "checking"
            )
            manager.check.assert_called_once_with()
            monitor.handle({"action": "updateAuto", "enabled": False})
            manager.toggle.assert_called_once_with(False)
            manager.snapshot.return_value = {"managed": True, "state": "ready"}
            with (self.base / "lock").open("a") as guard:
                fcntl.flock(guard, fcntl.LOCK_EX)
                self.assertIn("notice", monitor.handle(message))
                self.assertFalse(monitor.relaunch)
            self.assertEqual(monitor.handle(message), {"quitForUpdate": True})
            self.assertTrue(monitor.relaunch)

    def test_unknown_command(self):
        m = desktop.Monitor()
        with patch("desktop.subprocess.Popen") as spawn:
            m.handle({"action": "run", "mode": "rm"})
            spawn.assert_not_called()
        with self.assertRaises(KeyError):
            desktop.open_file("../../untrusted")
