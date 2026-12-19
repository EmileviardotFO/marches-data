"""Tests synthetiques des garde-fous Yahoo et du rapport de sante."""
import types
import unittest
from unittest.mock import patch
import pandas as pd
from collectors import prices_yahoo as yahoo
from checks import health

class FakeRun:
    def __init__(self):
        self.state = {}
        self.metrics = {}
        self.notes = []
        self.id = "test"
    def stamp(self, df, *a): return df

class ReliabilityTests(unittest.TestCase):
    def test_empty_batch_stops_without_penalising_tickers(self):
        tickers = [f"T{i:03}" for i in range(130)]
        run = FakeRun()
        with patch.object(yahoo, "universe", return_value=tickers), patch.object(yahoo, "download", return_value=pd.DataFrame()) as dl, patch.object(yahoo.time, "sleep"), patch.object(yahoo, "write_by_year"):
            yahoo.collect(run, "backfill", types.SimpleNamespace(limit=1500))
        self.assertEqual(dl.call_count, 1)
        self.assertTrue(run.metrics["arret_preventif"])
        self.assertEqual(run.metrics["non_tentes_arret"], 30)
        self.assertEqual(run.metrics["coverage_pct"], 0)
        self.assertEqual(run.state["fails"], {})
        self.assertEqual(run.state["backfilled"], [])

    def test_one_row_not_a_completed_history(self):
        run = FakeRun()
        df = pd.DataFrame({"ticker": ["A", "B", "B"], "date": ["2026-12-15", "2026-12-15", "2026-12-16"]})
        with patch.object(yahoo, "universe", return_value=["A", "B"]), patch.object(yahoo, "download", return_value=df), patch.object(yahoo.time, "sleep"), patch.object(yahoo, "write_by_year"):
            yahoo.collect(run, "backfill", types.SimpleNamespace(limit=1500))
        self.assertEqual(run.state["backfilled"], ["B"])
        self.assertEqual(run.metrics["coverage_pct"], 50)
        self.assertEqual(run.metrics["coverage_access_pct"], 100)
        self.assertEqual(run.metrics["backfill_une_date"], 1)

    def test_cursor_rotates_incomplete_batches(self):
        run = FakeRun()
        run.state["backfill_cursor"] = "B"
        df = pd.DataFrame({"ticker": ["C", "C"], "date": ["2026-12-15", "2026-12-16"]})
        with patch.object(yahoo, "universe", return_value=["A", "B", "C"]), patch.object(yahoo, "download", return_value=df) as dl, patch.object(yahoo.time, "sleep"), patch.object(yahoo, "write_by_year"):
            yahoo.collect(run, "backfill", types.SimpleNamespace(limit=1))
        self.assertEqual(dl.call_args.args[0], ["C"])
        self.assertEqual(run.state["backfill_cursor"], "C")

    def test_report_distinguishes_latest_failed_from_last_success(self):
        rep = {"date": "2026-12-18", "alerts": ["prices_yahoo : partiel"], "coverage": {}, "quality": {}, "costs": {}, "sources": {"prices_yahoo": {"statut": "partiel", "dernière réussite": "2026-12-18T12:00", "dernière observation": "2026-12-17", "lignes (dernier)": 42, "Mo vérifiés (dernier)": 0.1, "erreur": "partiel", "dernier passage": "2026-12-18T19:00", "mode dernier passage": "backfill", "statut dernier passage": "partiel", "lignes dernier passage": 1, "derniere reussite par mode": {"incremental": "2026-12-18T12:00", "backfill": None}}}}
        md = health.to_md(rep)
        self.assertIn("2026-12-18T19:00 | backfill | partiel | 1 | 2026-12-18T12:00 | ND", md)

if __name__ == "__main__":
    unittest.main()
