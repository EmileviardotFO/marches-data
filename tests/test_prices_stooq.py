import os, unittest
from types import SimpleNamespace as NS
from unittest import mock
from collectors import prices_stooq as s

class Stooq(unittest.TestCase):
    def ask(self, text=None, error=None, key="K123"):
        with mock.patch.dict(os.environ, {"STOOQ_KEY": key}), mock.patch.object(s, "http_get", side_effect=error, return_value=NS(text=text)) as g:
            try: return s.fetch("aapl", "2026-12-01"), g
            except Exception as e: return str(e), g

    def test_key_is_sent_and_rows_read(self):
        df, g = self.ask("Date,Open,High,Low,Close,Volume\n2026-12-23,1,2,1,2,10\n")
        self.assertEqual((df["ticker"][0], df["close"][0], g.call_args.kwargs["params"]["apikey"]), ("AAPL", 2, "K123"))

    def test_reasons_are_clear(self):
        self.assertIn("demande une clé", self.ask("<!DOCTYPE html><html>Get your apikey")[0])
        self.assertIn("page web", self.ask("<!DOCTYPE html><html>x")[0])
        self.assertIn("refuse ce programme", self.ask("<!DOCTYPE html><html>This site requires JavaScript to verify your browser.")[0])
        self.assertIn("quota", self.ask("Exceeded the daily hits limit")[0])

    def test_key_never_leaks(self):
        self.assertNotIn("K123", self.ask(error=RuntimeError("404 for https://stooq.com/q/d/l/?apikey=K123"))[0])

    def test_no_key_stops_before_any_request(self):
        with mock.patch.dict(os.environ, {"STOOQ_KEY": ""}), mock.patch.object(s, "http_get") as g:
            with self.assertRaisesRegex(RuntimeError, "STOOQ_KEY absente"): s.collect(None, "incremental", NS(limit=0))
            g.assert_not_called()
