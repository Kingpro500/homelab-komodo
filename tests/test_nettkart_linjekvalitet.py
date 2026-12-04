import datetime as dt
import importlib.machinery
import importlib.util
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo


LOADER = importlib.machinery.SourceFileLoader(
    "nettkart_linjekvalitet", "scripts/ct120/nettkart-linjekvalitet"
)
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
MOD = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(MOD)
TZ = ZoneInfo("Europe/Oslo")


class JitterTests(unittest.TestCase):
    def test_real_zero_is_preserved(self):
        samples = [(float(i * 5), 0.010, True) for i in range(5)]
        self.assertEqual(MOD.adjacent_jitter_p95(samples), 0.0)

    def test_gaps_do_not_create_adjacent_pairs(self):
        samples = [(0.0, 0.010, True), (5.0, 0.011, True), (15.0, 0.030, True)]
        self.assertEqual(MOD.adjacent_jitter_p95(samples), 1.0)

    def test_failed_samples_are_excluded(self):
        samples = [(0.0, 0.010, True), (5.0, 0.100, False), (10.0, 0.011, True)]
        self.assertIsNone(MOD.adjacent_jitter_p95(samples))

    def test_separate_targets_keep_values_separate(self):
        def fake_range(expr, start, end):
            ip = "9.9.9.9" if 'instance="9.9.9.9"' in expr else "1.1.1.1"
            base = 0.020 if ip == "9.9.9.9" else 0.010
            if "probe_success" in expr:
                values = [[0, "1"], [5, "1"]]
            else:
                values = [[0, str(base)], [5, str(base + 0.001)]]
            return [{"metric": {"instance": ip}, "values": values}]
        with patch.object(MOD, "prom_range", side_effect=fake_range):
            start = dt.datetime(2026, 12, 1, tzinfo=TZ)
            end = start + dt.timedelta(minutes=5)
            self.assertEqual(MOD.jitter_for_target(start, end, "1.1.1.1"), 1.0)
            self.assertEqual(MOD.jitter_for_target(start, end, "9.9.9.9"), 1.0)

    def test_ambiguous_series_returns_null(self):
        with patch.object(MOD, "prom_range", return_value=[{"values": []}, {"values": []}]):
            start = dt.datetime(2026, 12, 1, tzinfo=TZ)
            self.assertIsNone(MOD.jitter_for_target(start, start + dt.timedelta(days=1), "9.9.9.9"))


    def test_full_day_range_is_split_below_prometheus_limit(self):
        calls = []
        def fake_get(url):
            calls.append(url)
            return {"data": {"result": [{"metric": {"target": "x"}, "values": []}]}}
        start = dt.datetime(2026, 12, 1, tzinfo=TZ)
        with patch.object(MOD, "get", side_effect=fake_get):
            result = MOD.prom_range("metric", start, start + dt.timedelta(days=1))
        self.assertEqual(len(calls), 2)
        self.assertEqual(result[0]["metric"], {"target": "x"})

    def test_day_boundary_uses_local_midnight(self):
        captured = []
        def fake_prom(expr, at):
            captured.append(at)
            if "count_over_time" in expr:
                return 20.0
            if "probe_success" in expr:
                return 1.0
            return 0.010
        start = dt.datetime(2026, 12, 1, tzinfo=TZ)
        end = start + dt.timedelta(days=1)
        with patch.object(MOD, "prom", side_effect=fake_prom), \
             patch.object(MOD, "prom_results", return_value=[]), \
             patch.object(MOD, "jitter_for_day", return_value=0.0), \
             patch.object(MOD, "ps5_for_day", return_value=None):
            row = MOD.day_row(start.date(), end, [])
        self.assertIsNotNone(row)
        self.assertEqual(row["dato"], "2026-12-01")
        self.assertFalse(row["delvis"])

    def test_missing_data_keeps_latency_null(self):
        start = dt.datetime(2026, 12, 1, tzinfo=TZ)
        end = start + dt.timedelta(days=1)
        row = MOD.latency_for_day(start, end, None)
        self.assertIsNone(row["cloudflare"]["jitter_p95_ms"])
        self.assertIsNone(row["cloudflare"]["ping_p95_ms"])


if __name__ == "__main__":
    unittest.main()
