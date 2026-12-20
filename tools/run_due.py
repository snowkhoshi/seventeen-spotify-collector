"""Run the existing private Spotify collector on a standard hosted runner.

This wrapper publishes no private source or raw diagnostic logs. It validates
each dataset separately and uses the existing conflict-safe snapshot publisher.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run(repo, args, log, env=None):
    with log.open("ab") as output:
        return subprocess.run(
            args, cwd=repo, env=env, stdout=output, stderr=output,
            check=False,
        ).returncode


def git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ).stdout.strip()


def clean_ephemeral_checkout(repo, publish_enabled):
    # This checkout exists only for a disposable hosted-runner job.
    if publish_enabled:
        git(repo, "fetch", "origin", "main")
        git(repo, "reset", "--hard", "origin/main")
    else:
        git(repo, "reset", "--hard", "HEAD")
    git(repo, "clean", "-fd", "--", "data/")


def validate_snapshot(repo, kind, previous, report_date):
    data = repo / "data"
    current = read(data / f"{kind}.json")
    if current["date"] != report_date or current["date"] <= previous["date"]:
        raise ValueError("Not a new eligible reporting date")
    tracks = current["tracks"]
    releases = read(data / "catalog.json")[kind]
    expected = {tid for release in releases for tid in release["tracks"]}
    if not expected or not expected.issubset(tracks):
        raise ValueError("Expected track IDs are missing")
    if previous.get("source") != "historical spreadsheet" and not set(previous["tracks"]).issubset(tracks):
        raise ValueError("Previously tracked IDs disappeared")
    if any(type(count) is not int or count < 0 for count in tracks.values()):
        raise ValueError("Invalid stream total")
    unavailable = set(current.get("unavailable_tracks", []))
    if unavailable != {tid for tid, count in tracks.items() if count == 0}:
        raise ValueError("Unavailable counts must be explicitly annotated")
    positive = sum(tracks[tid] > 0 for tid in expected)
    if positive * 10 < len(expected) * 9:
        raise ValueError("More than 10% of expected counts are unavailable; retry instead")
    # Do not accept an entire member or unit being missing, even if the
    # overall completion rate remains above the threshold.
    artist_tracks = {}
    for release in releases:
        artist_tracks.setdefault(release["artist"], set()).update(release["tracks"])
    for ids in artist_tracks.values():
        if not any(tracks[tid] > 0 for tid in ids):
            raise ValueError("An entire artist is unavailable; retry instead")
    archive = data / "history" / kind / f"{kind}-{report_date}.json"
    if read(archive) != current:
        raise ValueError("Dated history differs from latest snapshot")
    return positive, len(expected)


def install_no_ci_hook(repo):
    # GitHub supports the skip-checks trailer to bypass private push workflows.
    # Cloudflare skipped the [skip ci] marker even at the end of the message.
    # Preserve two empty lines before the GitHub-specific trailer instead.
    hooks = Path(git(repo, "rev-parse", "--absolute-git-dir")) / "collector-hooks"
    hooks.mkdir(exist_ok=True)
    commit_msg = hooks / "commit-msg"
    commit_msg.write_text("#!/bin/sh\nprintf '\\n\\nskip-checks: true\\n' >> \"$1\"\n", encoding="utf-8")
    commit_msg.chmod(0o700)
    git(repo, "config", "core.hooksPath", str(hooks))
    git(repo, "config", "commit.cleanup", "verbatim")
    git(repo, "config", "user.name", "github-actions[bot]")
    git(repo, "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")


def publish(repo, kind, previous_date, report_date, log):
    git(repo, "add", "--", "data/")
    files = git(repo, "diff", "--cached", "--name-only").splitlines()
    old_archive = f"data/history/{kind}/{kind}-{previous_date}.json"
    new_archive = f"data/history/{kind}/{kind}-{report_date}.json"
    allowed = {f"data/{kind}.json", "data/catalog.json", "data/manifest.json", "data/state.json", new_archive, old_archive}
    if not files or not set(files).issubset(allowed):
        raise ValueError("Unexpected change outside the scoped snapshot files")
    if old_archive in files:
        status = git(repo, "diff", "--cached", "--name-status", "--", old_archive)
        if not status.startswith("A\t"):
            raise ValueError("An existing older snapshot must not be overwritten")
    if run(repo, [sys.executable, "tools/publish_snapshots.py"], log):
        raise RuntimeError("Conflict-safe publication failed")


def collect(repo, kind, publish_enabled, report_date, log):
    previous = read(repo / "data" / f"{kind}.json")
    if previous["date"] >= report_date:
        print(f"{kind}: {report_date} already saved; no collection necessary", flush=True)
        return True
    try:
        original_catalog = read(repo / "data/catalog.json")
        if run(repo, [sys.executable, "tools/catalog.py"], log):
            raise RuntimeError("Catalog generation failed")
        if original_catalog == read(repo / "data/catalog.json"):
            git(repo, "restore", "--", "data/catalog.json")
        env = os.environ.copy()
        env["FORCE_COLLECT"] = "false"
        env["COLLECTOR_CLASSPATH"] = (repo / "classpath.txt").read_text().strip()
        code = run(repo, [sys.executable, "tools/pipeline.py", kind], log, env)
        if code == 10:
            print(f"{kind}: Spotify has not refreshed; retry on the next hourly check", flush=True)
            return True
        if code:
            raise RuntimeError("Collector did not complete")
        snapshot = read(repo / "data" / f"{kind}.json")
        if snapshot["date"] == previous["date"]:
            print(f"{kind}: no new verified reporting date; retry hourly", flush=True)
            return True
        verified, total = validate_snapshot(repo, kind, previous, report_date)
        if run(repo, [sys.executable, "tools/validate_song_data.py"], log):
            raise RuntimeError("Private snapshot validator rejected collection")
        if publish_enabled:
            publish(repo, kind, previous["date"], report_date, log)
            persisted = read(repo / "data" / f"{kind}.json")
            if persisted["date"] < report_date:
                raise RuntimeError("Published date was not verified")
            print(f"{kind}: published {report_date}, {verified}/{total} exact counts", flush=True)
        else:
            print(f"{kind}: dry-run validation passed for {report_date}, {verified}/{total} exact counts; not published", flush=True)
        return True
    except Exception as exc:
        # Only known, fixed validation errors reach the public log.
        print(f"::warning::{kind}: collection or validation failed ({type(exc).__name__}); prior data preserved, retry hourly", flush=True)
        return False
    finally:
        clean_ephemeral_checkout(repo, publish_enabled)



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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repository", type=Path)
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()
    repo = args.repository.resolve()
    sys.path.insert(0, str(repo / "tools"))
    from reporting_window import available_reporting_date
    if args.publish:
        install_no_ci_hook(repo)
    target = available_reporting_date(dt.datetime.now(dt.timezone.utc)).isoformat()
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="spotify-private-log-") as directory:
        all_ok = collect_followers(repo, args.publish, Path(directory) / "followers.log") and all_ok
        for kind in ("group", "solo"):
            log = Path(directory) / f"{kind}.log"
            all_ok = collect(repo, kind, args.publish, target, log) and all_ok
    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
