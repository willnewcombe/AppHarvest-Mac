"""Availability, retries and migration of AppHarvest analytics statuses."""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock

from harvest import Archive, Pause, Problem
from sync_analytics import MODES, PENDING, analytics_status

ONGOING, SNAPSHOT = MODES


def req(rid="on", mode=ONGOING, *, inactive=False):
    return {
        "id": rid,
        "attributes": {"accessType": mode, "stoppedDueToInactivity": inactive},
    }


REPORTS = [{"id": "report", "attributes": {"name": "Discovery"}}]
INSTANCES = [{"id": "instance", "attributes": {"processingDate": "2026-11-03"}}]
SEGMENTS = [{"id": "file", "attributes": {"url": "https://do-not-display.local/"}}]
BODY = b"Date\tCounts\n2026-11-03\t3"


class SyncAnalyticsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.api = Mock(read_only=True)
        self.job = Archive(self.root, self.api)
        self.addCleanup(self.job.db.close)
        sink = redirect_stdout(io.StringIO())
        sink.__enter__()
        self.addCleanup(sink.__exit__, None, None, None)

    def check(self, *replies):
        self.api.items.side_effect = replies
        self.job.analytics("234")
        return self.rows()

    def rows(self):
        with sqlite3.connect(
            (self.root / "Index.sqlite").as_uri() + "?mode=ro", uri=True
        ) as db:
            self.addCleanup(db.close)
            snapshot = analytics_status(db)
        self.assertEqual(snapshot["legacy"], 0)
        encoded = json.dumps(snapshot)
        self.assertNotIn("do-not-display", encoded)
        self.assertNotIn("PRIVATE", encoded)
        self.assertEqual(len(snapshot["rows"]), 2)
        self.assertEqual(sum(snapshot["counts"].values()), 2)
        return {item["mode"]: item for item in snapshot["rows"]}

    def test_reader_works_before_any_analytics_and_legacy_ids_are_not_doubled(self):
        self.assertEqual(analytics_status(self.job.db)["rows"], [])
        for mode in MODES:
            self.job.mark("234/analytics/" + mode, "OK")
        self.assertEqual(analytics_status(self.job.db)["counts"]["waiting"], 2)
        for rid in ("PRIVATE-1", "PRIVATE-2"):
            self.job.mark("234/analytics/" + rid, PENDING)
        snapshot = analytics_status(self.job.db)
        self.assertEqual(snapshot["legacy"], 2)
        self.assertEqual(snapshot["counts"]["waiting"], 2)
        self.assertEqual({item["mode"] for item in snapshot["rows"]}, {"UNKNOWN"})
        self.assertNotIn("PRIVATE", json.dumps(snapshot))
        rows = self.check([req("PRIVATE-1"), req("PRIVATE-2", SNAPSHOT)], [], [])
        self.assertEqual({item["state"] for item in rows.values()}, {"waiting"})

    def test_legacy_archive_with_known_segment_mode_and_other_unknown(self):
        self.job.save(
            "234/analytics/rid/report/i/s/checksum",
            BODY,
            kind="analytics",
            mode=ONGOING,
        )
        self.job.mark("234/analytics/rid", "OK")
        self.job.mark("234/analytics/other", PENDING)
        snapshot = analytics_status(self.job.db)
        self.assertEqual(snapshot["legacy"], 2)
        self.assertEqual(snapshot["counts"]["waiting"], 1)
        self.assertEqual(snapshot["counts"]["ready"], 1)
        self.assertEqual(snapshot["rows"][0]["mode"], ONGOING)
        self.assertEqual(snapshot["rows"][0]["files"], 1)

    def test_first_mode_updates_before_second_finishes_without_double_counting(self):
        for rid in ("on", "snap"):
            self.job.mark("234/analytics/" + rid, PENDING)
        with self.assertRaises(Pause):
            self.check([req(), req("snap", SNAPSHOT)], [], Pause("Network paused"))
        snapshot = analytics_status(self.job.db)
        self.assertEqual(snapshot["counts"]["waiting"], 2)
        self.assertEqual(snapshot["legacy"], 1)
        self.assertEqual({row["mode"] for row in snapshot["rows"]}, set(MODES))

    def test_readonly_empty_inactive_and_retry_after_list_block(self):
        rows = self.check(Problem("403 PRIVATE https://do-not-display.local"))
        self.assertEqual(rows[SNAPSHOT]["state"], "blocked")
        self.assertEqual(rows[ONGOING]["state"], "blocked")
        rows = self.check([])
        self.assertEqual(rows[SNAPSHOT]["state"], "missing")
        rows = self.check([req(inactive=True)], [])
        self.assertEqual(rows[ONGOING]["state"], "stopped")
        self.assertIsNone(
            self.job.db.execute(
                "select k from status where k='234/analytics'"
            ).fetchone()
        )
        self.api.call.assert_not_called()

    def test_partial_segment_then_success_then_cache(self):
        segments = [
            *SEGMENTS,
            {"id": "f2", "attributes": {"url": "https://do-not-display.local/2"}},
        ]
        self.api.call.side_effect = [BODY, Problem("500 PRIVATE"), BODY]
        rows = self.check([req()], REPORTS, INSTANCES, segments)
        self.assertEqual(rows[ONGOING]["state"], "partial")
        self.assertEqual(rows[ONGOING]["files"], 1)
        rows = self.check([req()], REPORTS, INSTANCES, segments)
        self.assertEqual(rows[ONGOING]["state"], "ready")
        self.assertEqual(rows[ONGOING]["files"], 2)
        self.assertEqual(
            self.check([req()], REPORTS, INSTANCES)[ONGOING]["state"], "ready"
        )
        self.assertEqual(self.api.call.call_count, 3)
        self.assertFalse(
            self.job.db.execute("select * from status where state!='OK'").fetchall()
        )

    def test_empty_and_failure_are_distinct_and_clear_on_retry(self):
        rows = self.check(
            [req()],
            [],
        )
        self.assertEqual(rows[ONGOING]["state"], "waiting")
        for reply, expected in [
            ([Problem("403 PRIVATE")], "blocked"),
            ([REPORTS, Problem("503 PRIVATE")], "error"),
            ([REPORTS, INSTANCES, Problem("500 PRIVATE")], "error"),
            ([REPORTS, INSTANCES, []], "waiting"),
        ]:
            rows = self.check([req()], *reply)
            self.assertEqual(rows[ONGOING]["state"], expected)
            self.assertEqual(
                bool(
                    self.job.db.execute(
                        "select k from status where state=?", (PENDING,)
                    ).fetchone()
                ),
                expected == "waiting",
            )
        self.api.call.return_value = BODY
        self.assertEqual(
            self.check([req()], REPORTS, INSTANCES, SEGMENTS)[ONGOING]["state"], "ready"
        )
        self.assertFalse(
            self.job.db.execute("select * from status where state!='OK'").fetchall()
        )

    def test_new_snapshot_pending_despite_old_download_and_no_reposting(self):
        self.job.read_only = False
        self.api.items.return_value = [req(), req("old", SNAPSHOT)]
        self.api.call.return_value = {"data": req("PRIVATE", SNAPSHOT)}
        self.job.analytics("234", request_only=True)
        snapshot = analytics_status(self.job.db)
        self.assertEqual(snapshot["counts"]["waiting"], 1)
        requested = snapshot["rows"][0]["requested"]
        self.assertGreater(requested, 0)
        self.api.call.return_value = BODY
        rows = self.check(
            [req(), req("PRIVATE", SNAPSHOT), req("old", SNAPSHOT)],
            [],
            [],
            REPORTS,
            INSTANCES,
            SEGMENTS,
        )
        self.assertEqual(rows[SNAPSHOT]["state"], "waiting")
        self.assertEqual(rows[SNAPSHOT]["files"], 1)
        self.assertEqual(rows[SNAPSHOT]["requested"], requested)
        rows = self.check([req(), req("old", SNAPSHOT)], [], REPORTS, INSTANCES)
        self.assertEqual(rows[SNAPSHOT]["state"], "waiting")
        self.assertEqual(self.api.call.call_count, 2)
        self.assertTrue(self.job.recent("234/analytics/ONE_TIME_SNAPSHOT", 31))

    def test_post_denied_then_request_succeeds(self):
        self.job.read_only = False
        self.api.call.side_effect = [
            Problem("403 PRIVATE"),
            {"data": req("new", SNAPSHOT)},
        ]
        rows = self.check([req()], [])
        self.assertEqual(rows[SNAPSHOT]["state"], "blocked")
        rows = self.check([req()], [], [])
        self.assertEqual(rows[SNAPSHOT]["state"], "waiting")
        self.assertEqual(rows[ONGOING]["state"], "waiting")
        self.assertEqual(self.api.call.call_count, 2)

    def test_multiple_unordered_snapshots_without_local_post(self):
        self.api.call.return_value = BODY
        a, b = req("a", SNAPSHOT), req("b", SNAPSHOT)
        self.assertEqual(
            self.check([a, b], [], REPORTS, INSTANCES, SEGMENTS)[SNAPSHOT]["state"],
            "partial",
        )
        self.assertEqual(
            self.check([b, a], REPORTS, INSTANCES, [])[SNAPSHOT]["state"], "partial"
        )
