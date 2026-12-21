"""Actionable sync flags from a synthetic local archive."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sync_issues import issue_summary


class IssueSummaryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            create table status(k text primary key, state text, seen real);
            create table files(k text, digest text, meta text, seen real, primary key(k,digest));
        """)

    def group(self, rows):
        self.db.executemany("insert or replace into status values (?,?,?)", rows)
        before = self.db.total_changes
        summary = issue_summary(self.db, self.root)
        self.assertEqual(self.db.total_changes, before)
        return {g["kind"]: g for g in summary["groups"]}

    def test_only_current_flags_and_three_newest_examples(self):
        groups = self.group(
            [(f"{i}/analytics/req", "500 retry later", i) for i in range(140)]
            + [
                ("139/analytics/req", "OK", 141),
                ("138/analytics/req", "pending or unavailable", 142),
                ("137/analytics/req", "404 optional", 143),
                ("136/analytics/req", "410 expired", 144),
            ]
        )
        self.assertEqual(list(groups), ["retry-analytics"])
        group = groups["retry-analytics"]
        self.assertEqual(group["count"], 136)
        self.assertEqual(group["action"], "analytics")
        self.assertEqual([x["seen"] for x in group["examples"]], [135, 134, 133])
        cached = list(self.db.execute("select * from status order by seen desc"))
        self.assertEqual(
            issue_summary(self.db, self.root, issues=cached)["groups"], [group]
        )

    @patch("sync_issues._first_month", return_value="2025-12")
    def test_action_matches_sync_scope(self, _month):
        groups = self.group(
            [
                ("sales/v/SALES/SUMMARY/1_0/YEARLY/2017", "500 retry later", 6),
                (
                    "sales/v/SALES/SUMMARY/1_0/YEARLY",
                    "Remaining dates skipped after 500",
                    5,
                ),
                (
                    "sales/v/PRE_ORDER/SUMMARY/1_0/DAILY",
                    "Remaining dates skipped after Con",
                    4,
                ),
                ("finance/v/FINANCIAL/ZZ/2025-12", "ReadTimeout", 3),
                ("finance/v/FINANCIAL/ZZ/2025-11", "ProtocolError", 2),
                ("123/v1/apps/123/builds", "429", 1),
            ]
        )
        self.assertEqual(groups["retry-quick"]["count"], 3)
        self.assertEqual(groups["retry-full"]["count"], 3)
        self.assertEqual(groups["retry-quick"]["action"], "quick")
        self.assertEqual(groups["retry-full"]["action"], "full")

    def test_analytics_permission_partial_and_malformed(self):
        groups = self.group(
            [
                ("a/analytics/ONGOING", "403 Forbidden", 9),
                ("b/analytics", "No analytics requests visible", 8),
                ("c/analytics/req/report/instance", "incomplete", 7),
                ("d/analytics/req/report/instance/id", "Segment size mismatch", 6),
                ("sales/v/SALES/SUMMARY/1_0/DAILY/2026-01-01", "Damaged gzip", 5),
                ("sales/v/SUBSCRIBER/DETAILED/1_3/DAILY/2026-01-01", "Empty file", 4),
                ("apps", "401 Invalid key", 3),
                ("e/analytics/ONE_TIME_SNAPSHOT", "409 CONFLICT", 2),
            ]
        )
        self.assertEqual(groups["access"]["count"], 2)
        self.assertEqual(groups["requests"]["count"], 2)
        self.assertEqual(groups["access"]["action"], "settings")
        self.assertEqual(groups["requests"]["action"], "settings")
        self.assertEqual(groups["partial"]["action"], "analytics")
        for kind in ("quick", "full", "analytics"):
            self.assertEqual(groups["malformed-" + kind]["action"], kind)

    def test_import_errors_separate_and_private_fields_hidden(self):
        path = self.root / "Import-errors.csv"
        path.write_text(
            'request,error\nabc,"/Users/PRIVATE/a,b"\n\n,\ndef,"PRIVATE\\ntext"\n'
        )
        self.db.execute("insert into files values ('apps','digest','{}', 1)")
        groups = self.group(
            [
                ("apps", "403 PRIVATE https://example.invalid/a", 2),
                ("sync", "unexpected error PRIVATE", 3),
            ]
        )
        self.assertEqual(groups["imports"]["count"], 2)
        self.assertEqual(groups["imports"]["action"], "errors")
        self.assertEqual(groups["review"]["action"], "status")
        self.assertIn("Earlier copy indexed", groups["access"]["examples"][0]["state"])
        self.assertNotIn("PRIVATE", json.dumps(groups))
        self.assertNotIn("https://", json.dumps(groups))
        self.assertEqual(issue_summary(self.db, self.root)["importErrors"], 2)
        path.write_text("request,error\n")
        self.assertEqual(issue_summary(self.db, self.root)["importErrors"], 0)
        self.assertNotIn("imports", self.group([]))
