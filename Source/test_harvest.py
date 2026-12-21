import csv
import datetime
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import duckdb

from harvest import Apple, Archive, Problem, export, plan


class Fake:
    c = {"issuer": "team"}

    def __init__(self):
        self.posts = []
        self.downloads = 0

    def items(self, path):
        if path.endswith("analyticsReportRequests"):
            return [{"id": "on", "attributes": {"accessType": "ONGOING"}}]
        if path.endswith("snapshot/reports"):
            return []
        if path.endswith("/reports"):
            return [{"id": "rep", "attributes": {"name": "Discovery Standard"}}]
        if path.endswith("/instances"):
            return [
                {
                    "id": str(i),
                    "attributes": {
                        "processingDate": "2026-10-0" + str(i),
                        "granularity": "DAILY",
                    },
                }
                for i in (1, 2)
            ]
        if path.endswith("/segments"):
            return [
                {
                    "id": str(i),
                    "attributes": {"url": "https://sample/" + path.split("/")[-2]},
                }
                for i in (1, 2)
            ]
        raise AssertionError(path)

    def call(self, path, data=None, download=False):
        if data:
            self.posts.append(data)
            return {
                "data": {"id": "snapshot", "attributes": data["data"]["attributes"]}
            }
        if download:
            self.downloads += 1
            return gzip.compress(
                (
                    "Date\tEvent\tCounts\n2026-10-01\tImpression\t" + path[-1] + "\n"
                ).encode()
            )
        raise AssertionError(path)


class Tests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.api = Fake()
        self.a = Archive(self.root, self.api)
        self.addCleanup(self.a.db.close)

    def test_export(self):
        a = self.a
        a.analytics("123")
        a.analytics("123")
        self.assertEqual(len(self.api.posts), 1)
        self.assertEqual(self.api.downloads, 4)
        a.save(
            "reviews",
            json.dumps(
                [
                    {
                        "data": [
                            {
                                "id": "x",
                                "type": "customerReviews",
                                "attributes": {
                                    "rating": 4,
                                    "body": "PRIVATE",
                                    "reviewerNickname": "PRIVATE",
                                },
                            }
                        ]
                    }
                ]
            ).encode(),
            kind="catalog",
            app="123",
            name="customerReviews",
        )
        for price in ("2", "3"):
            a.save(
                "sale",
                gzip.compress(
                    (
                        "Title\tUnits\tCurrency of Proceeds\tDeveloper Proceeds\nDemo\t4\tGBP\t"
                        + price
                        + "\n"
                    ).encode()
                ),
                kind="sales",
                name="SALES",
                frequency="DAILY",
                reportDate="2026-10-01",
                vendor="v",
            )
        for _ in range(2):
            export(self.root, a.db)
        with duckdb.connect(str(self.root / "Portfolio.duckdb"), read_only=True) as db:
            self.assertEqual(
                db.execute("select count(*) from analytics").fetchone()[0], 2
            )
            self.assertEqual(db.execute("select count(*) from sales").fetchone()[0], 1)
        share = self.root / "Share"
        self.assertNotIn("PRIVATE", "".join(p.read_text() for p in share.iterdir()))
        for name, field, n in [
            ("Sales", "estimated_proceeds", 12),
            ("Analytics", "reported_total", 4),
        ]:
            with (share / (name + ".csv")).open() as f:
                self.assertEqual(float(next(csv.DictReader(f))[field]), n)

    def test_paging(self):
        api = Apple({}, "")
        api.call = Mock(
            side_effect=[
                {
                    "data": [1],
                    "links": {"next": "https://api.appstoreconnect.apple.com/p2"},
                },
                {"data": [2]},
            ]
        )
        self.assertEqual(api.items("/v1/apps"), [1, 2])

    def test_host(self):
        with self.assertRaises(Problem):
            Apple({}, "").call("https://example.com/test")

    def test_dates(self):
        jobs = list(plan(datetime.date(2026, 12, 21)))
        self.assertEqual(len({json.dumps(j) for j in jobs}), len(jobs))
        self.assertIn("2016", [j["reportDate"] for j in jobs])
        self.assertTrue(
            all(
                datetime.date.fromisoformat(j["reportDate"]).weekday() == 6
                for j in jobs
                if j["frequency"] == "WEEKLY"
            )
        )

    def test_interruption(self):
        api = Mock()
        a = Archive(self.root, api)
        api.call.side_effect = [Problem("404 none"), gzip.compress(b"Units\n3\n")]
        jobs = list(plan(datetime.date(2026, 12, 21)))[:2]
        a.reports("vendor", "sales", jobs)
        a.reports("vendor", "sales", jobs)
        self.assertEqual(api.call.call_count, 2)
        self.assertEqual(a.count, 1)
        a.db.close()


class PortfolioTest(unittest.TestCase):
    def test_portfolio(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch

        api = Mock()
        api.c = {"issuer": "test"}
        api.items.side_effect = lambda path: (
            [{"id": i, "attributes": {"name": "App " + i}} for i in ("1", "2")]
            if path == "/v1/apps"
            else []
        )
        api.pages.return_value = [{"data": []}]

        def call(path, params=None, data=None):
            if data:
                return {"data": {"id": "new", "attributes": data["data"]["attributes"]}}
            if path == "/v1/financeReports":
                return gzip.compress(
                    b"Apple Identifier\tPartner Share Currency\tExtended Partner Share\tQuantity\n1\tGBP\t9.25\t1\n"
                )
            return b"Title\tUnits\tDeveloper Proceeds\nDemo\t1\t4\n"

        api.call.side_effect = call
        jobs = list(plan(datetime.date(2026, 12, 21)))
        with (
            tempfile.TemporaryDirectory() as t,
            patch("harvest.plan", return_value=[jobs[0], jobs[-1]]),
            patch("harvest.months", return_value=["2026-01"]),
            redirect_stdout(io.StringIO()),
        ):
            root = Path(t)
            a = Archive(root, api)
            a.run(["123"])
            export(root, a.db)
            self.assertIn("9.25", (root / "Share/Finance.csv").read_text())
            self.assertEqual(len((root / "Share/Apps.csv").read_text().splitlines()), 3)
            self.assertEqual(
                sum(1 for c in api.call.call_args_list if c.kwargs.get("data")), 4
            )
            a.db.close()


if __name__ == "__main__":
    unittest.main()
