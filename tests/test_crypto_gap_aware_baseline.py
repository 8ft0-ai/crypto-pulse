from __future__ import annotations

import json
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import crypto_gap_aware_baseline as baseline
import generate_crypto_daily_report as daily

HOUR = timedelta(hours=1)
START = datetime(2026, 12, 4, 22, tzinfo=timezone.utc)
RECOVERY = datetime(2026, 12, 6, 4, tzinfo=timezone.utc)
FOCAL = datetime(2026, 12, 6, 23, tzinfo=timezone.utc)


def complete_points():
    return {
        FOCAL + i * HOUR: {
            symbol: (Decimal(1000 + i + 721), FOCAL + i * HOUR)
            for symbol in baseline.ASSETS
        }
        for i in range(-721, 1)
    }


def outage_points():
    return {s: p for s, p in complete_points().items() if not START <= s < RECOVERY}


class GapAwareBaselineTests(unittest.TestCase):
    def test_complete_reference_excludes_focal(self):
        result = baseline.evaluate(complete_points(), FOCAL)
        self.assertTrue(result["adequate"])
        self.assertEqual(result["common"]["valid"], 720)
        self.assertEqual(result["common"]["max_gap"], 0)
        for asset in result["assets"].values():
            self.assertEqual(asset["at_least_as_large"], 720)

    def test_actual_30_hour_outage_fails_distribution_despite_95_percent(self):
        result = baseline.evaluate(outage_points(), FOCAL)
        common = result["common"]
        self.assertEqual(common["valid"], 689)
        self.assertEqual(common["max_gap"], 31)
        self.assertEqual(common["missing"], [[START, RECOVERY]])
        self.assertLess(common["minimum_day"], 20)
        self.assertFalse(result["adequate"])
        self.assertTrue(all(a["at_least_as_large"] is None for a in result["assets"].values()))

    def test_recovery_does_not_bridge_outage(self):
        points = outage_points()
        self.assertIsNone(baseline.pair(points, RECOVERY, "BTC"))
        self.assertIsNotNone(baseline.pair(points, RECOVERY + HOUR, "BTC"))

    def test_per_asset_coverage_and_provider_time_gate(self):
        points = complete_points()
        slot = FOCAL - 100 * HOUR
        points[slot].pop("ETH")
        points[slot]["SOL"] = (Decimal(10), points[slot - HOUR]["SOL"][1])
        result = baseline.evaluate(points, FOCAL)
        self.assertEqual(result["assets"]["BTC"]["valid"], 720)
        self.assertEqual(result["assets"]["ETH"]["valid"], 718)
        self.assertEqual(result["assets"]["SOL"]["valid"], 718)
        self.assertEqual(result["common"]["valid"], 718)
        self.assertTrue(result["adequate"])

    def test_missing_focal_does_not_change_reference_or_choose_another_hour(self):
        points = complete_points()
        del points[FOCAL]
        result = baseline.evaluate(points, FOCAL)
        self.assertTrue(result["adequate"])
        for asset in result["assets"].values():
            self.assertEqual(asset["valid"], 720)
            self.assertIsNone(asset["focal"])
            self.assertIsNone(asset["at_least_as_large"])

    def test_actual_immutable_boundary_snapshots(self):
        paths = [
            "data/crypto/hourly/2026/12/05/0807_AEDT_source_snapshot.json",
            "data/crypto/hourly/2026/12/06/1507_AEDT_source_snapshot.json",
            "data/crypto/hourly/2026/12/06/1607_AEDT_source_snapshot.json",
        ]
        points = {}
        for rel in paths:
            snapshot = json.loads((ROOT / rel).read_text())
            self.assertEqual(snapshot["quality"]["status"], "valid-ok")
            slot = baseline.utc(snapshot["run"]["observation_hour_utc"])
            points[slot] = baseline.qualified_prices(snapshot, slot)
            self.assertEqual(set(points[slot]), set(baseline.ASSETS))
        self.assertEqual(set(points), {START - HOUR, RECOVERY, RECOVERY + HOUR})
        for symbol in baseline.ASSETS:
            self.assertIsNone(baseline.pair(points, RECOVERY, symbol))
            self.assertIsNotNone(baseline.pair(points, RECOVERY + HOUR, symbol))

    def test_zero_coverage_published_report_still_replays_exactly(self):
        day = date(2026, 12, 5)
        sha = "4dcbc457eedd0f5d17e106c9ce855d42937e9584"
        path = ROOT / "reports/crypto/daily/2026/12/05/2026-12-05_UTC.md"
        records = [{"hour": f"2026-12-05T{i:02d}:00:00Z", "status": "missing"} for i in range(24)]
        self.assertEqual(daily.render(day, sha, records).encode(), path.read_bytes())

    def test_current_zero_coverage_suppresses_focal_and_ranking(self):
        day = date(2026, 12, 5)
        records = [{"hour": f"2026-12-05T{i:02d}:00:00Z", "status": "missing"} for i in range(24)]
        with patch.object(baseline, "load_points", return_value={}):
            report = daily.render_current(ROOT, day, "a" * 40, records, {})
        self.assertIn("Accepted UTC hours: **0/24**", report)
        self.assertIn('analysis_contract: "crypto-gap-aware-analysis/v1"', report)
        self.assertIn("| BTC | — | — | 0 | — | — | unavailable |", report)
        self.assertIn("| BTC | 0/720 | unavailable | insufficient evidence |", report)
        self.assertIn("Baseline gate: **insufficient evidence**", report)

    def test_partial_day_uses_exact_capture_times_and_asset_specific_counts(self):
        records = []
        for i in range(24):
            rec = {"hour": f"2026-12-06T{i:02d}:00:00Z", "status": "missing"}
            if i in (4, 6):
                rec.update(status="valid-ok", actual=f"2026-12-06T{i:02d}:07:11Z",
                           path=f"data/{i}", sha256="a"*64, sources=["coingecko"],
                           prices={"BTC": Decimal(i), **({"ETH": Decimal(1)} if i == 4 else {})})
            records.append(rec)
        with patch.object(baseline, "load_points", return_value=outage_points()):
            report = daily.render_current(ROOT, date(2026, 12, 6), "a"*40, records, {})
        self.assertIn("First capture UTC", report)
        self.assertIn("| BTC | 2026-12-06T04:07:11Z | 2026-12-06T06:07:11Z | 2 |", report)
        self.assertIn("| ETH | — | — | 1 | — | — | unavailable |", report)
        self.assertIn("689/720", report)
        self.assertIn("Baseline gate: **insufficient evidence**", report)


if __name__ == "__main__":
    unittest.main()
