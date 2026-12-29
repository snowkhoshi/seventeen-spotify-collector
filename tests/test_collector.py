"""Local tests for production scheduling and safe snapshots (synthetic data only)."""

import json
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


class SnapshotTests(unittest.TestCase):
    def setUp(self):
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
