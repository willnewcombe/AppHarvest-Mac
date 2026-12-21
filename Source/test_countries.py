"""Offline storefront report tests."""

import json
import unittest

import duckdb

from countries import compute


class StorefrontTests(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("""create table catalog(id varchar, attrs json, report varchar);
            insert into catalog values
                ('111','{"sku":"s1","name":"Calculator"}','apps'),
                ('222','{"sku":"s2","name":"Tuner"}','apps');
            create table sales(period varchar,grain varchar,product_id varchar,parent varchar,country varchar,
                units bigint,proceeds_per_unit decimal(24,8),currency varchar,product_type varchar,vendor varchar,fields json);
            insert into sales values
                ('2026-11-29','DAILY','111','','GB',3,4.00,'GBP','1F','v','{}'),
                ('2026-11-30','DAILY','111','','FR',1,4.00,'EUR','1F','v','{}'),
                ('2026-12-01','DAILY','111','','GB',4,4.00,'GBP','1F','v','{}'),
                ('2026-12-02','DAILY','333','s1','GB',3,2.00,'GBP','IAY','v','{}'),
                ('2026-12-02','DAILY','111','','GB',-1,4.00,'GBP','1F','v','{}'),
                ('2026-12-02','DAILY','111','','GB',5,0.00,'GBP','3F','v','{}'),
                ('2026-12-02','DAILY','111','','GB',3,0.00,'GBP','7F','v','{}'),
                ('2026-12-02','DAILY','111','','DE',20,0.00,'EUR','1','v','{}'),
                ('2026-12-02','DAILY','222','','DE',10,1.20,'EUR','1','v','{}'),
                ('2026-12-02','WEEKLY','222','','DE',100,1.20,'EUR','1','v','{}');""")

    def view(self, app="", currency="GBP"):
        result = compute(self.db, "2026-12-01", "2026-12-02", app, currency)
        return result, {m["code"]: m for m in result["markets"]}

    def test_country_attribution(self):
        res, markets = self.view()
        self.assertEqual(markets["DE"]["downloads"], 30)
        self.assertIsNone(markets["DE"]["amount"])
        self.assertEqual(markets["GB"]["downloads"], 4)
        self.assertEqual(markets["GB"]["paid"], 7)
        self.assertEqual(markets["GB"]["amount"], 18)
        self.assertEqual(markets["GB"]["previous"], 3)
        self.assertEqual(markets["FR"]["downloads"], 0)
        self.assertEqual(markets["FR"]["previous"], 1)
        self.assertEqual(markets["DE"]["leader"], "Calculator")
        self.assertEqual(res["pick"]["downloads"], 20)
        self.assertEqual(res["pick"]["elsewhere"], 7)
        self.assertEqual(self.view("111")[1]["GB"]["amount"], 18)
        json.dumps(res, allow_nan=False)

    def test_multiple_currencies(self):
        self.db.execute("""insert into sales values
                ('2026-12-02','DAILY','333','s1','DE',2,1.99,'USD','IA1','v','{}')""")
        res, markets = self.view(currency="EUR")
        self.assertEqual(markets["DE"]["amount"], 12)
        self.assertEqual(markets["DE"]["paid"], 12)
        self.assertIsNone(res["pick"])
        self.assertEqual(self.view("111", "USD")[1]["DE"]["amount"], 3.98)
        self.assertEqual(self.view("222", "EUR")[1]["DE"]["downloads"], 10)
        self.assertIsNone(self.view(currency="")[1]["GB"]["amount"])

    def test_missing_coverage(self):
        self.db.execute("delete from sales where period='2026-11-30'")
        res, markets = self.view()
        self.assertFalse(res["compare"])
        self.assertIsNone(markets["GB"]["previous"])
        self.db.execute("delete from sales")
        self.assertEqual(self.view()[1], {})

    def test_missing_price(self):
        self.db.execute("update sales set proceeds_per_unit=null where country='DE'")
        res, markets = self.view(currency="EUR")
        self.assertIsNone(markets["DE"]["amount"])
        self.assertIsNone(markets["DE"]["paid"])
        self.assertIsNone(res["pick"])

    def test_ambiguous_sku(self):
        self.db.execute(
            """insert into catalog values ('444','{"sku":"s1","name":"Other"}','apps')"""
        )
        self.assertEqual(self.view("111")[1]["GB"]["amount"], 12)
        self.assertEqual(self.view()[1]["GB"]["amount"], 18)
