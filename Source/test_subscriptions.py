import json
import unittest

import duckdb

from subscriptions import compute


class SubscriptionsTests(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect()
        self.addCleanup(self.db.close)
        self.db.execute(
            "create table reports(kind varchar, report varchar, period varchar, grain varchar, meta json, fields json, app_id varchar)"
        )

    def add(
        self,
        fields,
        report="App Store Subscription State Standard",
        aid="1",
        issued="2026-01-05",
        instance="current",
        kind="analytics",
        grain="DAILY",
    ):
        payload = {
            "Subscription Name": "Plan",
            "App Name": "Tool",
            "App Apple ID": aid,
            **fields,
        }
        self.db.execute(
            "insert into reports values (?,?,?,?,?,?,?)",
            [
                kind,
                report,
                issued,
                grain,
                json.dumps({"instance": instance}),
                json.dumps(payload),
                aid if kind == "analytics" else None,
            ],
        )

    def result(self, app=""):
        return compute(self.db, "2026-01-01", "2026-01-07", app)

    def test_revised_states_and_overlaps(self):
        row = {
            "Date": "2026-01-04",
            "State Metric": "Full price",
            "Auto-Renew Status": "Auto-renew on",
            "Counts": "10",
        }
        self.add(row, issued="2026-01-04", instance="old")
        self.add(row, report="App Store Subscription State Detailed")
        self.add(row, grain="WEEKLY")
        self.add(
            {"Active Standard Price Subscriptions": "10"},
            kind="sales",
            report="SUBSCRIPTION",
            issued="2026-01-04",
        )
        self.add({**row, "Date": "2026-01-03"})
        self.add({**row, "Date": "2026-01-08"})
        self.add({**row, "Counts": "3"})
        self.add(
            {
                **row,
                "Counts": "2",
                "Auto-Renew Status": "Auto-renew off",
                "State Metric": "Paid offers",
            }
        )
        self.add({**row, "State Metric": "Voluntarily churned"})
        self.add({**row, "State Metric": "Free trials"})
        data = self.result()
        self.assertEqual(
            data["snapshot"],
            {"paid": 5, "known": 5, "off": 2, "trials": 10, "retry": 0, "grace": 0},
        )
        self.assertEqual(data["date"], "2026-01-04")
        self.assertEqual(data["stateDays"], 2)
        self.assertEqual(data["flows"], {})

    def test_events_use_event_date_on_corrections(self):
        info = {
            "Event Date": "2026-01-03",
            "Counts": "15",
            "Event Grouping": "Voluntary Churn",
        }
        name = "App Store Subscription Event Standard"
        self.add(info, name, issued="2026-01-03")
        self.add({**info, "Counts": "2"}, name)
        self.add({**info, "Event Grouping": "Renewals", "Counts": 4}, name)
        self.add(
            {
                **info,
                "Event Date": "2026-01-02",
                "Event Grouping": "Renewals",
                "Counts": 3,
            },
            name,
        )
        self.add({**info, "Event Date": "2025-12-31"}, name)
        self.add(
            {"Event": "Cancel", "Quantity": "5"},
            report="SUBSCRIPTION_EVENT",
            kind="sales",
            issued="2026-01-03",
        )
        self.assertEqual(self.result()["flows"], {"cancelled": 2, "renewals": 7})
        self.assertEqual(self.result()["eventDays"], 2)
        self.assertEqual(self.result()["snapshot"], {})
        self.assertEqual(self.result()["plans"][0]["renewals"], 7)

    def test_fallback_and_app_filter(self):
        self.add(
            {
                "Active Standard Price Subscriptions": 2,
                "Pay As You Go Promotional Offer Subscriptions": "3",
                "Free Trial Win-Back Offers": "1",
                "Billing Retry": 2,
                "Subscribers": 999,
            },
            report="SUBSCRIPTION",
            kind="sales",
        )
        self.add(
            {"Event": "Subscribe", "Quantity": "3"},
            report="SUBSCRIPTION_EVENT",
            kind="sales",
        )
        self.add(
            {"Date": "2026-01-03", "Counts": "4", "State Metric": "Paid offers"},
            aid="2",
        )
        self.add(
            {"Event": "Renew", "Quantity": "2"},
            report="SUBSCRIPTION_EVENT",
            kind="sales",
            aid="2",
        )
        self.assertEqual(self.result("1")["snapshot"]["paid"], 5)
        self.assertEqual(self.result("1")["snapshot"]["trials"], 1)
        self.assertEqual(self.result("1")["snapshot"]["off"], None)
        self.assertEqual(self.result("2")["snapshot"]["paid"], 4)
        self.assertEqual(self.result("1")["flows"], {"starts": 3})
        self.assertEqual(self.result()["missingApps"], 1)
        self.assertEqual(self.result()["snapshot"]["paid"], 5)
        self.assertEqual(self.result("3")["snapshot"], {})
        self.assertEqual(self.result("3")["plans"], [])

    def test_missing_columns_and_malformed_records(self):
        self.add({"Date": "2026-01-04", "State Metric": "Unknown", "Counts": 3})
        self.add({"Date": "2026-01-04", "State Metric": "Free trials", "Counts": "abc"})
        self.assertEqual(self.result()["skipped"], 2)
        self.assertEqual(self.result()["snapshot"], {})
        self.assertEqual(compute(self.db, "", "", ""), {})


if __name__ == "__main__":
    unittest.main()
