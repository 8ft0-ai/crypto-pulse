from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import crypto_gap_aware_baseline as baseline
import generate_crypto_daily_report as daily
import daily_publication as daily_pub
import resolve_crypto_observation_hour_adjacency as adjacency
from validate_crypto_daily_report import validate_daily
from validate_crypto_snapshot import load_config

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

    def test_frozen_phase13_source_identity(self):
        raw = Path(adjacency.__file__).read_bytes()
        self.assertEqual(adjacency._git_blob_sha(raw), "d7ca33806c1d2cdbf113c40d0b158efdabfe4ca9")

    def test_historical_timestamp_offsets_and_unqualified_values(self):
        path = ROOT / "data/crypto/hourly/2026/12/05/0807_AEDT_source_snapshot.json"
        snapshot = json.loads(path.read_text())
        slot = START - HOUR
        expected = baseline.qualified_prices(snapshot, slot)
        snapshot["run"]["generated_at_utc"] = snapshot["run"]["generated_at_utc"].replace("Z", "+00:00")
        for asset in snapshot["market"]["assets"]:
            asset["last_updated"] = asset["last_updated"].replace("Z", "+00:00")
        self.assertEqual(baseline.qualified_prices(snapshot, slot), expected)
        self.assertEqual(daily.utc(snapshot["run"]["generated_at_utc"]),
                         baseline.utc(snapshot["run"]["generated_at_utc"]))
        snapshot["run"]["generated_at_utc"] = "not-a-timestamp"
        self.assertEqual(baseline.qualified_prices(snapshot, slot), {})
        snapshot["run"]["generated_at_utc"] = "2026-12-04T21:07:12"
        self.assertEqual(baseline.qualified_prices(snapshot, slot), {})

    def test_malformed_capture_outside_reporting_day_does_not_block_evidence(self):
        day = date(2026, 12, 6)
        path = "data/crypto/hourly/2026/12/05/0807_AEDT_source_snapshot.json"
        snapshot = json.loads((ROOT / path).read_text())
        snapshot["run"]["generated_at_utc"] = "not-a-timestamp"
        with patch.object(daily, "git", side_effect=[
            (path + "\n").encode(), json.dumps(snapshot).encode()
        ]):
            records = daily.evidence(ROOT, "a" * 40, day, {})
        self.assertEqual(len(records), 24)
        self.assertTrue(all(row["status"] == "missing" for row in records))

        # An invalid or ambiguous slot must still fail closed.
        for hour in ("2026-12-06T04:00:00Z", "2026-12-04T21:30:00Z", "invalid"):
            with self.subTest(hour=hour):
                snapshot["run"]["observation_hour_utc"] = hour
                with patch.object(daily, "git", side_effect=[
                    (path + "\n").encode(), json.dumps(snapshot).encode()
                ]), self.assertRaisesRegex(daily.DailyReportError, "Unclassifiable source snapshot"):
                    daily.evidence(ROOT, "a" * 40, day, {})

    def test_integrated_outage_generation_and_independent_replay(self):
        day = date(2026, 12, 6)
        cutoff = datetime(2026, 12, 7, 1, tzinfo=timezone.utc)
        paths = [
            "data/crypto/hourly/2026/12/05/0807_AEDT_source_snapshot.json",
            "data/crypto/hourly/2026/12/06/1507_AEDT_source_snapshot.json",
            "data/crypto/hourly/2026/12/06/1607_AEDT_source_snapshot.json",
        ]
        with tempfile.TemporaryDirectory(prefix="cryptopulse-outage-replay-") as tmp:
            root = Path(tmp)

            def git(*args):
                env = {**os.environ, "GIT_AUTHOR_DATE": "2026-12-06T23:30:00Z",
                       "GIT_COMMITTER_DATE": "2026-12-06T23:30:00Z"}
                return subprocess.run(["git", "-C", str(root), *args], check=True,
                                      env=env, capture_output=True, text=True).stdout.strip()

            config_path = root / "config/crypto_sources.yml"
            config_path.parent.mkdir()
            config_path.write_bytes((ROOT / "config/crypto_sources.yml").read_bytes())
            for rel in paths:
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / rel).read_bytes())
            # Older, nonparticipating legacy blobs force multiple batch reads.
            legacy_dir = root / "data/crypto/hourly/2026/01/01"
            legacy_dir.mkdir(parents=True)
            for i in range(70):
                (legacy_dir / f"legacy-{i:03d}_source_snapshot.json").write_text("{}")
            git("init", "-q", "-b", "main")
            git("config", "user.name", "Offline outage proof")
            git("config", "user.email", "offline@example.invalid")
            git("add", ".")
            git("commit", "-q", "-m", "Immutable boundary fixtures")
            sha = git("rev-parse", "HEAD")
            git("update-ref", "refs/remotes/origin/main", sha)
            config = load_config(config_path)

            with (patch.object(baseline, "_read_batch", wraps=baseline._read_batch) as calls,
                  patch.object(adjacency, "_bytes_at_commit", wraps=adjacency._bytes_at_commit) as single):
                points = baseline.load_points(root, sha, FOCAL, config)
            self.assertEqual(calls.call_count, 2)
            self.assertEqual([len(call.args[1].splitlines()) for call in calls.call_args_list], [64, 9])
            single.assert_not_called()
            # Compare the new bounded index against the unchanged canonical loader.
            canonical = adjacency.load_observation_hour_population(root, sha)
            bounded = baseline.load_window_population(root, sha, slot_range=(FOCAL - 721 * HOUR, FOCAL))
            expected = {key: value for key, value in canonical.items()
                        if FOCAL - 721 * HOUR <= baseline.utc(key) <= FOCAL}
            self.assertEqual(bounded, expected)
            self.assertEqual(set(points), {START - HOUR, RECOVERY, RECOVERY + HOUR})
            for symbol in baseline.ASSETS:
                self.assertIsNone(baseline.pair(points, RECOVERY, symbol))
                self.assertIsNotNone(baseline.pair(points, RECOVERY + HOUR, symbol))
            self.assertEqual(baseline.evaluate(points, FOCAL)["common"]["valid"], 1)

            path, slots = daily.generate(root, sha, day, root / "reports/crypto/daily",
                                         config_path, cutoff)
            raw = path.read_bytes()
            self.assertIn(b"Accepted UTC hours: **2/24**", raw)
            self.assertIn(b"Common valid pairs: **1/720**", raw)
            self.assertIn(b"Baseline gate: **insufficient evidence**", raw)
            self.assertIn(b"| BTC | 1/720 | unavailable | insufficient evidence |", raw)
            validate_daily(path, root)
            hours = [{"hour": row["hour"], "status": row["status"],
                      "path": row.get("path"), "sha256": row.get("sha256")} for row in slots]
            rel = path.relative_to(root).as_posix()
            att = daily_pub.build_attestation(
                reporting_date_utc=day.isoformat(), trusted_main_sha=sha,
                expected_main_base_sha=sha,
                source_config_sha256=hashlib.sha256(config_path.read_bytes()).hexdigest(),
                hours=hours, report_path=rel, report_bytes=raw, candidate_head_sha="b" * 40,
                candidate_branch="automation/daily-publication-9001-1-2026-12-06",
                pull_request_number=4, generation_workflow_id=55, generation_run_id=9001,
                generation_run_attempt=1, publication_app_actor_id=77,
                publication_app_slug="cryptopulse-publication")
            daily_pub.independently_validate_candidate(root, att, raw, [rel])
            tampered = raw.replace(b"Common valid pairs: **1/720**", b"Common valid pairs: **720/720**")
            self.assertNotEqual(tampered, raw)
            # Even an attestation claiming the tampered bytes cannot bypass independent replay.
            tampered_att = dict(att, report_sha256=hashlib.sha256(tampered).hexdigest())
            with self.assertRaisesRegex(daily_pub.DailyPublicationError, "replay differs"):
                daily_pub.independently_validate_candidate(root, tampered_att, tampered, [rel])

            # A misfiled duplicate outside the date window must still disqualify its claimed slot.
            duplicate = legacy_dir / "misfiled_source_snapshot.json"
            duplicate.write_bytes((ROOT / paths[1]).read_bytes())
            git("add", str(duplicate.relative_to(root)))
            git("commit", "-q", "-m", "Misfiled duplicate fixture")
            duplicate_sha = git("rev-parse", "HEAD")
            points = baseline.load_points(root, duplicate_sha, FOCAL, config)
            self.assertNotIn(RECOVERY, points)

            # Re-run with an offset-form historical capture; the isolated fixture is not archive data.
            duplicate.unlink()
            prior = root / paths[0]
            snapshot = json.loads(prior.read_text())
            snapshot["run"]["generated_at_utc"] = snapshot["run"]["generated_at_utc"].replace("Z", "+00:00")
            prior.write_text(json.dumps(snapshot))
            git("add", "-A", "data")
            git("commit", "-q", "-m", "Explicit-offset historical fixture")
            offset_sha = git("rev-parse", "HEAD")
            git("update-ref", "refs/remotes/origin/main", offset_sha)
            points = baseline.load_points(root, offset_sha, FOCAL, config)
            self.assertEqual(set(points), {START - HOUR, RECOVERY, RECOVERY + HOUR})
            path.unlink()
            path, _ = daily.generate(root, offset_sha, day, root / "reports/crypto/daily",
                                     config_path, cutoff)
            validate_daily(path, root)
            self.assertIn(b"Baseline gate: **insufficient evidence**", path.read_bytes())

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
