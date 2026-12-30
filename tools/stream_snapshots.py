"""Collect, validate and publish group and solo snapshots independently."""
import os
import sys
from collector_runtime import read, run, git, clean_ephemeral_checkout


def validate_snapshot(repo, kind, previous, report_date):
    data = repo / "data"
    current = read(data / f"{kind}.json")
    if current["date"] != report_date or current["date"] <= previous["date"]:
        raise ValueError("Not a new eligible reporting date")
    tracks = current["tracks"]
    # The private pipeline and hosted validation must agree on the report-day catalog.
    # run_due.py adds the private tools path before invoking this validator.
    from catalog import collectable_releases
    releases = collectable_releases(read(data / "catalog.json")[kind], report_date)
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
