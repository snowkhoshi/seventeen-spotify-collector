"""Hosted scheduler for the private Spotify implementation; no private data or logs."""
import argparse
import datetime as dt
from pathlib import Path
import sys
import tempfile

from collector_runtime import configure_publisher
from follower_snapshots import collect_followers
from stream_snapshots import collect


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repository", type=Path)
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()
    repo = args.repository.resolve()
    sys.path.insert(0, str(repo / "tools"))
    from reporting_window import available_reporting_date
    if args.publish:
        configure_publisher(repo)
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="spotify-private-log-") as directory:
        all_ok = collect_followers(repo, args.publish, Path(directory) / "followers.log") and all_ok
        for kind in ("group", "solo"):
            # Re-evaluate the cutoff for each independent dataset.
            target = available_reporting_date(dt.datetime.now(dt.timezone.utc)).isoformat()
            log = Path(directory) / f"{kind}.log"
            all_ok = collect(repo, kind, args.publish, target, log) and all_ok
    if not all_ok:
        sys.exit(1)



if __name__ == "__main__":
    main()
