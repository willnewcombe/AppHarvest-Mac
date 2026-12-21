"""Exercise only synthetic local reports. No real team, credentials or network calls."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import agent_reports as agent
from export import export
from harvest import Archive
from sync_progress import SyncProgress

DAY = "2026-11-30"
PREVIOUS = "2026-11-29"
HEADER = "Apple Identifier\tParent Identifier\tCountry Code\tProduct Type Identifier\tUnits\tDeveloper Proceeds\tCurrency of Proceeds\n"
WINDOW = {"start": DAY, "end": DAY}


class AgentReportsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.root = home / "AppHarvest Data"
        self.base = home / "Application Support"
        folders = patch.multiple(agent, ROOT=self.root, BASE=self.base)
        folders.start()
        self.addCleanup(folders.stop)

    def catalogue(self, count=2):
        self.job = Archive(self.root, None)
        self.addCleanup(self.job.db.close)
        items = [
            {
                "id": str(i),
                "type": "apps",
                "attributes": {
                    "name": f"Tool {i}",
                    "sku": f"PRIVATE-SKU-{i}",
                    "bundleId": "PRIVATE-BUNDLE",
                },
            }
            for i in range(1, count + 1)
        ]
        self.job.save(
            "apps",
            json.dumps([{"data": items}]).encode(),
            kind="catalog",
            name="apps",
            app="",
        )
        self.job.save(
            "reviews",
            json.dumps(
                [
                    {
                        "data": [
                            {
                                "id": "PRIVATE",
                                "type": "customerReviews",
                                "attributes": {
                                    "body": "PRIVATE-CUSTOMER",
                                    "reviewerNickname": "PRIVATE",
                                },
                            }
                        ]
                    }
                ]
            ).encode(),
            kind="catalog",
            name="customerReviews",
            app="1",
        )

    def sales(self, date, rows, vendor="PRIVATE-VENDOR", frequency="DAILY"):
        self.job.save(
            f"sales/{vendor}/SALES/SUMMARY/1_0/{frequency}/{date}",
            (HEADER + rows).encode(),
            kind="sales",
            name="SALES",
            frequency=frequency,
            reportDate=date,
            vendor=vendor,
        )

    def analytics(self, ident, name, rows, date=DAY):
        key = f"1/analytics/PRIVATE-REQUEST/{ident}/instance"
        self.job.save(
            key + "/segment/checksum",
            rows.encode(),
            kind="analytics",
            app="1",
            name=name,
            granularity="DAILY",
            instance="instance",
            processingDate=date,
            mode="ONGOING",
        )
        self.job.mark(key, "OK")

    def tool(self, name, args=None):
        data = agent.call_tool(name, {} if args is None else args)
        text = json.dumps(data, allow_nan=False)
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn("https://", text)
        return data

    def test_tool_contract_missing_archive_does_not_create_folders(self):
        self.assertEqual(
            {t["name"] for t in agent.TOOLS},
            {
                "list_apps",
                "sync_status",
                "sales_summary",
                "countries",
                "subscriptions",
                "acquisition",
            },
        )
        for t in agent.TOOLS:
            self.assertFalse(t["inputSchema"]["additionalProperties"])
            self.assertEqual(self.tool(t["name"])["status"], "missing")
        self.assertFalse(self.root.exists())
        self.assertFalse(self.base.exists())

    def test_refuse_unexpected_and_unsafe_arguments_before_io(self):
        cases = [
            ("get_sql", {}),
            ("sync_status", {"path": "/PRIVATE"}),
            ("list_apps", {"offset": 0}),
            ("acquisition", {"currency": "GBP"}),
            ("subscriptions", {"app_id": 1}),
            ("countries", {"currency": "eur"}),
            ("sales_summary", {"app_id": "../test"}),
            ("sales_summary", {"start": "20260101"}),
            ("sales_summary", {"end": "2026-02-29"}),
            ("sales_summary", {"end": "2026-01-01", "start": "2026-01-02"}),
            ("sales_summary", {"start": "2020-01-01", "end": "2021-01-01"}),
            ("sales_summary", {"app_id": "' OR 1=1;"}),
            ("sales_summary", {"app_id": None}),
            ("sales_summary", {"currency": "GBP\n"}),
            ("list_apps", []),
            ("list_apps", None),
        ]
        for name, args in cases:
            with self.subTest(args=args), self.assertRaises(agent.ReportError) as error:
                agent.call_tool(name, args)
            self.assertNotIn("PRIVATE", str(error.exception))

    def test_catalogue_and_sales_match_daily_dashboard_across_currencies(self):
        self.catalogue()
        self.sales(
            DAY,
            "1\t\tGB\t1F\t5\t0\tGBP\n"
            "inapp\tPRIVATE-SKU-1\tGB\tIA1\t2\t3.5\tGBP\n"
            "inapp\tPRIVATE-SKU-1\tGB\tIA1\t-1\t3.5\tGBP\n"
            "1\t\tUS\t1\t4\t2\tUSD\n"
            "2\t\tGB\t7\t9\t0\tGBP\n"
            "orphan\t\tFR\tIA1\t1\t1.25\tGBP\n",
        )
        self.sales(PREVIOUS, "1\t\tGB\t1F\t3\t0.50\tGBP\n")
        self.sales("2026", "1\t\tGB\t1F\t9000\t1\tGBP\n", frequency="YEARLY")
        export(self.root, self.job.db)
        before = {
            p.relative_to(self.root): p.stat().st_mtime_ns for p in self.root.rglob("*")
        }
        apps = self.tool("list_apps")
        self.assertEqual(
            apps["apps"],
            [{"app_id": "1", "name": "Tool 1"}, {"app_id": "2", "name": "Tool 2"}],
        )
        self.assertEqual(apps["currencies"], ["GBP", "USD"])
        data = self.tool("sales_summary")
        self.assertEqual((data["start"], data["end"]), ("2026-11-01", DAY))
        self.assertEqual(data["totals"]["current"]["downloads"], 12)
        self.assertEqual(data["totals"]["current"]["estimated_proceeds"], 6.25)
        self.assertEqual(data["unassigned"]["current"]["estimated_proceeds"], 1.25)
        self.assertFalse(data["comparison_available"])
        one = self.tool("sales_summary", dict(WINDOW, app_id="1"))
        self.assertTrue(one["comparison_available"])
        self.assertEqual(one["totals"]["current"]["estimated_proceeds"], 3.5)
        self.assertEqual(one["totals"]["previous"]["downloads"], 3)
        self.assertEqual(one["totals"]["previous"]["estimated_proceeds"], 1.5)
        usd = self.tool("sales_summary", dict(WINDOW, currency="USD"))
        self.assertEqual(usd["totals"]["current"]["downloads"], 9)
        self.assertEqual(usd["totals"]["current"]["estimated_proceeds"], 8)
        self.assertIsNone(usd["totals"]["previous"]["estimated_proceeds"])
        countries = self.tool("countries", dict(WINDOW, app_id="1"))
        self.assertEqual(countries["markets"][0]["code"], "GB")
        self.assertEqual(countries["markets"][0]["amount"], 3.5)
        with self.assertRaises(agent.ReportError):
            self.tool("countries", {"app_id": "999"})
        self.assertEqual(
            before,
            {
                p.relative_to(self.root): p.stat().st_mtime_ns
                for p in self.root.rglob("*")
            },
        )

    def test_missing_vendor_days_and_non_numeric_proceeds(self):
        self.catalogue()
        self.sales(DAY, "1\t\tGB\t1F\t4\tbad\tGBP\n")
        self.sales(PREVIOUS, "1\t\tGB\t1F\t3\t1.5\tGBP\n")
        self.sales(PREVIOUS, "2\t\tUS\t1F\t1\t2.00\tUSD\n", vendor="PRIVATE-VENDOR-2")
        export(self.root, self.job.db)
        data = self.tool("sales_summary", WINDOW)
        self.assertFalse(data["comparison_available"])
        self.assertEqual(data["coverage"]["all_vendor_days"], 0)
        self.assertEqual(data["coverage"]["previous_all_vendor_days"], 1)
        self.assertIsNone(data["totals"]["current"]["estimated_proceeds"])
        self.assertEqual(data["totals"]["current"]["invalid_proceeds_rows"], 1)
        self.assertEqual(data["totals"]["current"]["downloads"], 4)

    def test_dashboard_analytics_and_subscriptions_use_matching_date_fields(self):
        self.catalogue()
        self.analytics(
            "discovery",
            "App Store Discovery and Engagement Standard",
            "Date\tEvent\tPage Type\tSource Type\tCounts\n2026-11-01\tPage View\tProduct Page\tApp Store Search\t20\n",
        )
        self.analytics(
            "downloads",
            "App Store Downloads Standard",
            "Date\tDownload Type\tPage Type\tSource Type\tCounts\n2026-11-01\tFirst-time download\tProduct Page\tApp Store Search\t4\n",
        )
        self.analytics(
            "state",
            "Subscription State Standard",
            "Date\tState Metric\tCounts\tApp Name\tSubscription Name\tSubscriber ID\n"
            "2026-11-20\tFull Price\t10\tTool 1\tPremium\tPRIVATE\n"
            "2026-11-21\tFull Price\t12\tTool 1\tPremium\tPRIVATE\n",
        )
        self.analytics(
            "events",
            "Subscription Event Standard",
            "Event Date\tEvent Grouping\tCounts\tApp Name\tSubscription Name\tSubscriber ID\n"
            "2026-11-24\tRenewals\t3\tTool 1\tPremium\tPRIVATE\n",
        )
        export(self.root, self.job.db)
        acquisition = self.tool("acquisition", {"app_id": "1"})
        self.assertEqual(acquisition["end"], "2026-11-01")
        self.assertEqual(acquisition["totals"]["page_downloads_per_100_views"], 20)
        subs = self.tool("subscriptions", {"app_id": "1"})
        self.assertEqual(subs["end"], "2026-11-24")
        self.assertEqual(subs["date"], "2026-11-21")
        self.assertEqual(subs["snapshot"]["paid"], 12)
        self.assertEqual(subs["flows"]["renewals"], 3)
        self.assertEqual(
            self.tool("subscriptions", {"app_id": "2"})["status"], "missing"
        )

    def test_sync_status_without_export_no_error_text_credentials_or_request_ids(self):
        self.catalogue()
        self.sales(DAY, "1\t\tGB\t1F\t4\t1\tGBP\n")
        self.job.mark("1/analytics/PRIVATE-RID", "pending or unavailable")
        self.job.mark("sales/PRIVATE", "403 PRIVATE https://PRIVATE/")
        self.base.mkdir()
        (self.base / "account.json").write_text("PRIVATE")
        job = SyncProgress(self.base, "quick", True)
        job.finish("incomplete", note="PRIVATE")
        result = self.tool("sync_status")
        self.assertEqual(result["analytics"]["counts"]["waiting"], 1)
        self.assertEqual(result["analytics"]["waiting_by_app"][0]["app_id"], "1")
        self.assertEqual(result["daily_sales"]["last"], DAY)
        self.assertEqual(result["last_apple_sync"]["state"], "incomplete")
        self.assertEqual(result["report_flags"], 1)

    def test_list_caps_and_safe_corrupt_database_error(self):
        self.catalogue(102)
        export(self.root, self.job.db)
        result = self.tool("list_apps")
        self.assertEqual(result["app_count"], 102)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["apps"]), 100)
        (self.root / "Portfolio.duckdb").write_bytes(b"PRIVATE")
        with self.assertRaises(agent.ReportError) as caught:
            self.tool("list_apps")
        self.assertNotIn("PRIVATE", str(caught.exception))
        self.assertNotIn(str(self.root), str(caught.exception))
