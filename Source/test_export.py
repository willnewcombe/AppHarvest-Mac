"""Apple report fixtures without account or network access."""

import csv
import gzip
import tempfile
import unittest
from pathlib import Path

from export import export, rows
from harvest import Archive


class ExportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.archive = Archive(self.root, None)
        self.addCleanup(self.archive.db.close)

    def table(self, name):
        with (self.root / "Share" / (name + ".csv")).open(newline="") as fp:
            return list(csv.DictReader(fp))

    def make_segment(self, instance, part, checksum, amount, day="02"):
        group = f"123/analytics/request/report/{instance}"
        key = f"{group}/{part}/{checksum}"
        body = (
            "Date\tEvent\tPage Type\tEngagement\xa0Type\tApp Version\tCounts\tUnique Counts\tCampaign\n"
            f"2026-11-01\tTap\tProduct Page\tButton\t4.2\t{amount}\t5\tPrivate\n"
        )
        self.archive.save(
            key,
            gzip.compress(body.encode("utf-8-sig")),
            kind="analytics",
            app="123",
            name="Discovery Detailed",
            mode="ONGOING",
            instance=instance,
            granularity="DAILY",
            processingDate=f"2026-11-{day}",
        )
        self.archive.mark(group, "OK")
        return key

    def test_corrected_multipart(self):
        self.make_segment("A", "first", "v1", 10)
        self.make_segment("A", "first", "v2/ab", 3)
        self.make_segment("A", "second", "v1", 4)
        export(self.root, self.archive.db)
        report = self.table("Analytics")
        self.assertEqual(len(report), 1)
        self.assertEqual(float(report[0]["reported_total"]), 7)
        self.assertEqual(report[0]["page_type"], "Product Page")
        self.assertEqual(report[0]["engagement_type"], "Button")
        self.assertEqual(report[0]["app_version"], "4.2")
        self.assertNotIn("Private", str(report))

    def test_one_damaged_segment_invalidates_whole_revision(self):
        self.make_segment("A", "first", "v1", 10)
        self.make_segment("B", "first", "v1", 2, "03")
        key = self.make_segment("B", "second", "v1", 8, "03")
        digest = self.archive.db.execute(
            "select digest from files where k=?", (key,)
        ).fetchone()[0]
        (self.root / "Raw" / digest[:2] / digest).write_bytes(b"bad")
        export(self.root, self.archive.db)
        report = self.table("Analytics")
        self.assertEqual(len(report), 1)
        self.assertEqual(float(report[0]["reported_total"]), 10)
        self.assertIn(key, (self.root / "Import-errors.csv").read_text())

    def test_quoted_text_and_refunds(self):
        header = (
            "Apple Identifier\tTitle\tUnits\tCurrency of Proceeds\tDeveloper Proceeds\n"
        )
        data = (
            header + "123\t=1+2\t2\tGBP\t.70\n" + header + "123\t=1+2\t-1\tGBP\t.70\n"
        )
        self.archive.save(
            "sales",
            gzip.compress(data.encode("utf-16")),
            kind="sales",
            name="SALES",
            frequency="DAILY",
            reportDate="2026-11-01",
        )
        export(self.root, self.archive.db)
        table = self.table("Sales")
        self.assertEqual(len(table), 1)
        self.assertEqual(float(table[0]["estimated_proceeds"]), 0.7)
        self.assertEqual(table[0]["net_units"], "1")
        self.assertEqual(table[0]["title"], "'=1+2")
        self.assertEqual(list(rows(b'\r\nA,B\n"a,b",2\n')), [{"A": "a,b", "B": "2"}])

    def test_finance_currency_footer(self):
        header = "Apple Identifier\tPartner Share Currency\tQuantity\tExtended Partner Share\n"
        body = header + "123\tGBP\t1\t1.10\n123\tUSD\t7\t2.50\nTotals\t\t8\t3.60\n"
        self.archive.save(
            "finance",
            body.encode(),
            kind="finance",
            name="FINANCIAL",
            reportDate="2026-11",
        )
        export(self.root, self.archive.db)
        report = self.table("Finance")
        self.assertEqual(
            {r["currency"]: float(r["final_proceeds"]) for r in report},
            {"GBP": 1.1, "USD": 2.5},
        )


if __name__ == "__main__":
    unittest.main()
