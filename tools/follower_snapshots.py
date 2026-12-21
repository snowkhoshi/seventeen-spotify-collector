"""Collect independently verified follower observations without exposing raw logs."""
import datetime as dt
import os
import subprocess
import sys
from collector_runtime import read, run, git, clean_ephemeral_checkout


def follower_due(repo, log):
    with log.open("ab") as output:
        result = subprocess.run(
            [sys.executable, "tools/solo_followers_due.py"], cwd=repo,
            stdout=subprocess.PIPE, stderr=output, text=True, check=True,
        )
    if "due=true" in result.stdout.splitlines():
        return True
    if "due=false" in result.stdout.splitlines():
        return False
    raise ValueError("Unexpected follower gate output")



def collect_followers(repo, publish_enabled, log):
    try:
        if not follower_due(repo, log):
            print("Solo/unit followers: current; no scan needed", flush=True)
            return True
        path = repo / "data/solo-followers.json"
        previous = read(path)
        env = os.environ.copy()
        env["COLLECTOR_CLASSPATH"] = (repo / "classpath.txt").read_text().strip()
        env["SVT_FOLLOWERS_FULL_SCAN"] = "1"
        if run(repo, [sys.executable, "tools/collect_solo_followers.py"], log, env):
            raise RuntimeError("Follower collection failed")
        current = read(path)
        if current == previous:
            print("Solo/unit followers: no new exact readings; retry remains enabled", flush=True)
            return True
        old_history = previous.get("history", {})
        history = current.get("history", {})
        for date, records in old_history.items():
            if date not in history or not set(records).issubset(history[date]):
                raise ValueError("Existing follower history was removed")
        for date, records in history.items():
            for artist, record in records.items():
                if record == old_history.get(date, {}).get(artist):
                    continue
                observed = dt.datetime.fromisoformat(record["captured_at"])
                if observed.tzinfo is None or observed.date().isoformat() != date:
                    raise ValueError("Observation date does not match timestamp")
                if type(record.get("count")) is not int or record["count"] <= 0 or record.get("source") != "spotify-exact-followers":
                    raise ValueError("Invalid exact follower count")
                if observed > dt.datetime.now(dt.timezone.utc):
                    raise ValueError("Future observation")
        if publish_enabled:
            git(repo, "add", "--", "data/solo-followers.json")
            if git(repo, "diff", "--cached", "--name-only").splitlines() != ["data/solo-followers.json"]:
                raise ValueError("Unexpected staged follower files")
            if run(repo, [sys.executable, "tools/publish_snapshots.py"], log):
                raise RuntimeError("Follower publication failed")
            print("Solo/unit followers: verified observations published; only missing profiles retry", flush=True)
        else:
            print("Solo/unit followers: verified dry run; not published", flush=True)
        return True
    except Exception as exc:
        print(f"::warning::Solo/unit followers: collection or validation failed ({type(exc).__name__}); retry remains enabled", flush=True)
        return False
    finally:
        clean_ephemeral_checkout(repo, publish_enabled)

