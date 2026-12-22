# SEVENTEEN Spotify collector

The public, hosted GitHub Actions scheduler for SEVENTEEN Spotify statistics. The website implementation, private collector code, all credentials, and saved history remain in `snowkhoshi/svt-spotify`. No private files, raw logs, stream snapshots or tokens are published here.

## Automation (New York local time)

| Workflow | Timing | Purpose |
| --- | --- | --- |
| `collect.yml` | **6:00 PM America/New_York every day**, with a gated 6:11 PM recovery check | Check previous-day group/solo streaming reports and the current follower reporting window. |
| `retry.yml` | **Every hour, only while pending**, including after midnight | Retry only datasets/profiles still missing verified data. Disabled automatically when all are current. |
| `check.yml` | Relevant source pushes or manual dispatch | Local syntax and unit tests only; no production secrets or publishing. |
| `smoke.yml` | Manual dispatch or changes to the smoke workflow | Verify two exact public counters; never publish. |

Schedules follow Eastern daylight-saving time. GitHub-hosted cron jobs may start a few minutes late. No job waits or sleeps for an hour between attempts. The 6 PM run re-enables retries when needed. If GitHub misses that trigger while hourly retries are disabled, the 6:11 PM recovery check can re-enable them. A change to the production schedule on main also runs one immediate due-date check; unrelated pushes do not trigger collection. Both scheduled times use the same independent reporting gates and skip browser collection when the dates are current. No scheduled collection runs in the private repository.

## Source

- `tools/run_due.py` — thin entry point; check followers and each stream dataset independently.
- `tools/collector_runtime.py` — disposable checkout, Git publishing identity, and private log execution.
- `tools/stream_snapshots.py` — exact snapshot validation and scoped publication.
- `tools/follower_snapshots.py` — independent exact-profile observations and safe publication.
- `tests/` — regression tests without private data.

The production workflow checks out private `main` using the existing repository-scoped `SVT_PRIVATE_REPO_TOKEN` Actions secret. It never grants secrets to pull requests or uploads private diagnostic artifacts. The private repository's date gate and conflict-safe publisher remain authoritative. Cloudflare builds the website from private `main` after verified data is committed.

A green run may mean no fresh data was available or all windows were already current. Check the final reporting-window gate and the committed dates. Never assign live counts to an older missing date.

To run a manual check, select the daily workflow and **Run workflow**. Uncheck publish for a dry run; it will not commit data or change hourly retry state.
