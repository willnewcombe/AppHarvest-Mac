import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import desktop
from harvest import Archive
from export import export
from insights import read_report


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "Portfolio.duckdb"
        self.job = Archive(self.root, None)
        self.addCleanup(self.job.db.close)
        self.cmd = {
            "section": "countries",
            "app": "111",
            "start": "2026-11-01",
            "end": "2026-11-30",
            "currency": "GBP",
        }

    def test_report_types_and_export(self):
        self.assertEqual(read_report(self.path, self.cmd)["status"], "missing")
        self.job.save(
            "apps",
            json.dumps(
                [
                    {
                        "data": [
                            {
                                "id": "111",
                                "type": "apps",
                                "attributes": {"name": "Tool", "sku": "tool"},
                            }
                        ]
                    }
                ]
            ).encode(),
            kind="catalog",
            app="",
            name="apps",
        )
        self.job.save(
            "sales/1/SALES/SUMMARY/1_0/DAILY/2026-11-05",
            b"Apple Identifier\tUnits\tCountry Code\tProduct Type Identifier\tDeveloper Proceeds\tCurrency of Proceeds\n111\t4\tGB\t1\t1.75\tGBP\n",
            kind="sales",
            name="SALES",
            frequency="DAILY",
            reportDate="2026-11-05",
            vendor="1",
        )
        export(self.root, self.job.db)
        for section in ["subscriptions", "acquisition", "countries"]:
            result = read_report(self.path, dict(self.cmd, section=section))
            self.assertEqual(result["status"], "ok")
            json.dumps(result, allow_nan=False)
        self.assertEqual(result["value"]["markets"][0]["amount"], 7)

    def test_range_validation(self):
        for field, value in [
            ("section", "arbitrary"),
            ("app", "'"),
            ("currency", "GBP;"),
            ("end", "2028-01-01"),
        ]:
            with self.assertRaises(ValueError):
                read_report(self.path, dict(self.cmd, **{field: value}))

    def test_brief(self):
        with (
            patch.object(desktop, "ROOT", self.root),
            patch.object(desktop, "open_file") as show,
        ):
            desktop.Monitor().handle(
                {"action": "brief", "content": "# Demo", "path": "/untrusted"}
            )
            paths = list((self.root / "Share").glob("Portfolio-review-*.md"))
            self.assertEqual(paths[0].read_text(), "# Demo")
            show.assert_called_once_with("share")
