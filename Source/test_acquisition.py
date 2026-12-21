"""Acquisition tests use Apple's public column names and fabricated events."""

import json
import unittest
import duckdb
from acquisition import compute

DISC = "App Store Discovery and Engagement"
DOWN = "App Store Downloads"


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect()
        self.addCleanup(self.db.close)
        self.db.execute(
            "create table analytics(app_id varchar, event_date varchar, grain varchar, report varchar, fields json)"
        )

    def add(
        self,
        family,
        event,
        count,
        page="Product Page",
        ident="123",
        source="App Store Search",
        day="01",
        variant="Standard",
        grain="DAILY",
    ):
        row = {
            "Source Type": source,
            "Page Type": page,
            "Counts": str(count),
            "Unique Counts": "999",
        }
        row["Event" if family == DISC else "Download Type"] = event
        self.db.execute(
            "insert into analytics values (?,?,?,?,?)",
            [ident, "2026-11-" + day, grain, family + " " + variant, json.dumps(row)],
        )

    def result(self, app=""):
        return compute(self.db, "2026-11-01", "2026-11-02", app)

    def test_daily_only_one_variant(self):
        self.add(DISC, "Impression", 380, "No Page")
        self.add(DISC, "Page View", 8)
        self.add(DISC, "Page View", 4, source="Web Referrer")
        self.add(DISC, "Page View", 86, "In-App Event")
        self.add(DISC, "Page View", 50, variant="Detailed")
        self.add(DISC, "Page View", 50, day="03")
        self.add(DISC, "Tap", 97)
        self.add(DOWN, "First-time Download", 3)
        self.add(DOWN, "First-time Download", 1, grain="WEEKLY")
        self.add(DOWN, "First-time Download", 1, variant="Detailed")
        self.add(DOWN, "First-Time Download", 5, page="No Page")
        self.add(DOWN, "First-time Download", 1, page="Store Sheet")
        self.add(DOWN, "Manual Update", 99)
        self.add(DOWN, "Auto-update", 99)
        self.add(DOWN, "Restore", 99)
        self.add(DOWN, "Redownload", 99)
        result = self.result()
        self.assertEqual(
            result["totals"],
            dict(
                impressions=380,
                views=12,
                first=9,
                pageFirst=3,
                direct=5,
                pairedViews=12,
                pairedFirst=3,
            ),
        )
        self.assertEqual(result["channels"]["Web referrer"]["views"], 4)
        self.assertFalse(result["detailed"])
        self.assertEqual(result["apps"]["123"]["matched"], 1)
        self.assertEqual(result["apps"]["123"]["daily"], 1)

    def test_missing_dates_and_apps(self):
        self.add(DISC, "Page view", 20)
        self.add(DOWN, "First-time Download", 4)
        self.add(DISC, "Page View", 20, day="02", variant="Detailed")
        self.add(DOWN, "First-time Download", 7, ident="789")
        self.assertEqual(self.result()["totals"]["pairedFirst"], 4)
        self.assertEqual(self.result()["totals"]["first"], 11)
        self.assertEqual(self.result("123")["totals"]["views"], 40)
        self.assertEqual(self.result()["totals"]["pairedViews"], 20)
        self.assertTrue(self.result()["detailed"])
        self.assertEqual(self.result()["apps"]["123"]["matched"], 1)
        self.assertEqual(self.result()["apps"]["123"]["daily"], 2)
        self.assertIsNone(self.result("789")["totals"]["pairedFirst"])

    def test_missing_is_unknown(self):
        self.assertEqual(self.result()["daily"], 0)
        self.add(DISC, "Impression", 80)
        self.add(DOWN, "First-time Download", "unavailable")
        self.assertIsNone(self.result()["totals"]["views"])
        self.assertIsNone(self.result()["totals"]["first"])
        self.assertEqual(self.result()["matched"], 0)

    def test_reported_zero_preserved(self):
        self.add(DOWN, "First-time Download", 0)
        self.assertEqual(self.result()["totals"]["first"], 0)
        self.assertIsNone(self.result()["totals"]["direct"])
