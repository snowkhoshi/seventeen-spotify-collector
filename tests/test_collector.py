"""Local tests for production scheduling and safe snapshots (synthetic data only)."""

import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from stream_snapshots import validate_snapshot


class ScheduleTests(unittest.TestCase):
    def test_production_schedule_and_narrow_watchdog_wake(self):
        daily = (ROOT / ".github/workflows/collect.yml").read_text()
        trigger = daily.split("permissions:", 1)[0]
        self.assertIn("cron: '0 18 * * *'", trigger)
        self.assertIn("timezone: 'America/New_York'", trigger)
        self.assertIn("  push:\n    branches: [main]\n    paths:\n      - '.github/collector-wake.json'\n", trigger)
        self.assertEqual(trigger.count("push:"), 1)
        self.assertNotIn("'.github/workflows/**'", trigger)
        self.assertIn("cron: '11 18 * * *'", trigger)
        self.assertIn("cron: '23 19,22 * * *'", trigger)
        self.assertEqual(trigger.count("cron:"), 3)
        self.assertIn("group: spotify-hosted-streams", daily)
        self.assertIn("cancel-in-progress: false", daily)
        self.assertIn("if: github.ref == 'refs/heads/main'", daily)
        self.assertIn("if: steps.gate.outputs.run == 'true' || steps.gate.outputs.due == 'true'", daily)
        self.assertIn("if: steps.gate.outputs.run == 'false' && steps.gate.outputs.due == 'false'", daily)
        self.assertIn("python3 tools/gate.py", daily)
        self.assertIn("python3 tools/solo_followers_due.py", daily)
        self.assertNotIn("cat .github/collector-wake.json", daily)
        retry = (ROOT / ".github/workflows/retry.yml").read_text()
        self.assertIn("cron: '17 0-17,19-23 * * *'", retry)
        self.assertIn("timezone: 'America/New_York'", retry)
        self.assertIn("uses: ./.github/workflows/collect.yml", retry)
        self.assertIn('CURRENT: ${{ needs.collect.outputs.current }}', daily)
        self.assertIn("operation=disable", daily)
        self.assertIn("operation=enable", daily)
        self.assertNotIn("sleep 3600", daily)


def synthetic_private_release_filter(entries, report_date):
    """Credential-free stand-in for the private catalog contract during public CI."""
    reporting_day = date.fromisoformat(report_date)
    if reporting_day.isoformat() != report_date:
        raise ValueError("Expected ISO reporting date")

    def eligible(entry):
        if not entry.get("admin_added"):
            return True
        raw = entry.get("release_date")
        if not isinstance(raw, str):
            return False
        try:
            released = date.fromisoformat(raw)
        except ValueError:
            return False
        return released.isoformat() == raw and released <= reporting_day

    return [entry for entry in entries if eligible(entry)]


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.filter = Mock(side_effect=synthetic_private_release_filter)
        self.catalog_patch = patch.dict(sys.modules, {"catalog": SimpleNamespace(collectable_releases=self.filter)})
        self.catalog_patch.start()
        self.addCleanup(self.catalog_patch.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.data = self.repo / "data"
        (self.data / "history/group").mkdir(parents=True)
        self.date = "2026-12-20"
        self.previous = {"date": "2026-12-19", "tracks": {"a": 1, "b": 2}}
        self.current = {"date": self.date, "tracks": {"a": 2, "b": 3}}
        self.write("catalog.json", {"group": [{"artist": "SEVENTEEN", "tracks": ["a", "b"]}]})
        self.save()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, filename, doc):
        (self.data / filename).write_text(json.dumps(doc))

    def save(self):
        self.write("group.json", self.current)
        self.write(f"history/group/group-{self.date}.json", self.current)

    def test_verified_snapshot(self):
        self.assertEqual(validate_snapshot(self.repo, "group", self.previous, self.date), (2, 2))

    def catalog_with_admin(self, release_date=None):
        return {"group": [
            {"artist": "SEVENTEEN", "tracks": ["a", "b"], "release_date": "2099-01-01"},
            {"artist": "Joshua", "tracks": ["future"], "admin_added": True, "release_date": release_date},
        ]}

    def test_future_admin_release_not_required_before_release(self):
        catalog = self.catalog_with_admin("2026-12-21")
        self.write("catalog.json", catalog)
        self.assertEqual(validate_snapshot(self.repo, "group", self.previous, self.date), (2, 2))
        self.filter.assert_called_once_with(catalog["group"], self.date)

    def test_admin_release_required_on_release_date(self):
        self.write("catalog.json", self.catalog_with_admin(self.date))
        with self.assertRaisesRegex(ValueError, "Expected track IDs are missing"):
            validate_snapshot(self.repo, "group", self.previous, self.date)
        self.current["tracks"]["future"] = 12
        self.save()
        self.assertEqual(validate_snapshot(self.repo, "group", self.previous, self.date), (3, 3))

    def test_admin_release_required_after_release(self):
        self.write("catalog.json", self.catalog_with_admin("2026-12-18"))
        with self.assertRaisesRegex(ValueError, "Expected track IDs are missing"):
            validate_snapshot(self.repo, "group", self.previous, self.date)

    def test_invalid_admin_date_excluded_without_guessing(self):
        for raw in [None, "2026-99-99", "20261220", 20261220]:
            with self.subTest(raw=raw):
                self.write("catalog.json", self.catalog_with_admin(raw))
                self.assertEqual(validate_snapshot(self.repo, "group", self.previous, self.date), (2, 2))

    def test_future_release_does_not_weaken_previous_track_check(self):
        self.write("catalog.json", self.catalog_with_admin("2026-12-21"))
        self.previous["tracks"]["historical"] = 7
        with self.assertRaisesRegex(ValueError, "Previously tracked IDs disappeared"):
            validate_snapshot(self.repo, "group", self.previous, self.date)

    def test_due_artist_still_requires_positive_track(self):
        self.write("catalog.json", {"group": [
            {"artist": "SEVENTEEN", "tracks": ["a", "b"] + [str(i) for i in range(8)]},
            {"artist": "Joshua", "tracks": ["future"], "admin_added": True, "release_date": self.date},
        ]})
        self.current["tracks"].update({str(i): 100 for i in range(8)})
        self.current["tracks"]["future"] = 0
        self.current["unavailable_tracks"] = ["future"]
        self.save()
        with self.assertRaisesRegex(ValueError, "An entire artist is unavailable"):
            validate_snapshot(self.repo, "group", self.previous, self.date)

    def test_missing_private_helper_fails_closed(self):
        with patch.dict(sys.modules, {"catalog": None}):
            with self.assertRaises(ModuleNotFoundError):
                validate_snapshot(self.repo, "group", self.previous, self.date)

    def test_reject_stale_date(self):
        self.current["date"] = self.previous["date"]
        self.save()
        with self.assertRaises(ValueError):
            validate_snapshot(self.repo, "group", self.previous, self.date)

    def test_reject_missing_track(self):
        self.current["tracks"].pop("b")
        self.save()
        with self.assertRaises(ValueError):
            validate_snapshot(self.repo, "group", self.previous, self.date)

    def test_reject_archive_mismatch(self):
        self.write(f"history/group/group-{self.date}.json", self.previous)
        with self.assertRaises(ValueError):
            validate_snapshot(self.repo, "group", self.previous, self.date)

    def test_reject_unannotated_zero(self):
        self.current["tracks"]["a"] = 0
        self.save()
        with self.assertRaises(ValueError):
            validate_snapshot(self.repo, "group", self.previous, self.date)

    def test_reject_too_many_missing_counts(self):
        self.current["tracks"]["a"] = 0
        self.current["unavailable_tracks"] = ["a"]
        self.save()
        with self.assertRaises(ValueError):
            validate_snapshot(self.repo, "group", self.previous, self.date)


if __name__ == "__main__":
    unittest.main()
