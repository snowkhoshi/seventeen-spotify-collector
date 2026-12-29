# SEVENTEEN Spotify collector

The public, hosted GitHub Actions scheduler for SEVENTEEN Spotify statistics. The website implementation, private collector code, all credentials, and saved history remain in `snowkhoshi/svt-spotify`. No private files, raw logs, stream snapshots or tokens are published here.

## Automation (New York local time)

| Workflow | Timing | Purpose |
| --- | --- | --- |
| `collect.yml` | **6:00 PM America/New_York every day**, with gated 6:11, 7:23 and 10:23 PM recovery checks | Check previous-day group/solo streaming reports and the current follower reporting window. |
| `retry.yml` | **At minute :17 each hour, only while pending**, including after midnight | Retry only datasets/profiles still missing verified data. Disabled automatically when all are current. |
| `check.yml` | Relevant source pushes or manual dispatch | Local syntax and unit tests only; no production secrets or publishing. |
| `smoke.yml` | Manual dispatch or changes to the smoke workflow | Verify two exact public counters; never publish. |

Schedules follow Eastern daylight-saving time. GitHub-hosted cron events can be delayed significantly or dropped; the additional gated recovery windows remain scheduled independently of the pending-only retry workflow. No job waits or sleeps for an hour between attempts. The 6 PM run re-enables retries when needed. If GitHub misses that trigger while hourly retries are disabled, any scheduled recovery check can re-enable them. Production collection can additionally be triggered by a manually dispatched run or a narrow main-branch push to `.github/collector-wake.json`; unrelated and workflow-source-only pushes do not trigger it. All trigger paths use the same independent reporting gates, shared workflow concurrency, and skip browser collection when the dates are current. No scheduled collection runs in the private repository.

## Independent watchdog wake

If a reporting date is still due and the latest collector runs have no `requested`, `waiting`, `pending`, `queued`, or `in_progress` run, an authorized maintainer automation may update only `.github/collector-wake.json` on `main`. The public marker contains only `reporting_date` (ISO calendar day), `requested_at` (UTC timestamp), and a short operational `reason`. It grants no credentials or access; the collector never executes or reads its contents. Never write a second marker during the same hour, while a run is active, or once all reporting windows are current. The authoritative reporting dates and fresh-counter checks remain inside the private collector.

## Source

- `tools/run_due.py` — thin entry point; check followers and each stream dataset independently.
- `tools/collector_runtime.py` — disposable checkout, Git publishing identity, and private log execution.
- `tools/stream_snapshots.py` — exact snapshot validation and scoped publication.
- `tools/follower_snapshots.py` — independent exact-profile observations and safe publication.
- `tests/` — regression tests without private data.

The production workflow checks out private `main` using the existing repository-scoped `SVT_PRIVATE_REPO_TOKEN` Actions secret. It never grants secrets to pull requests or uploads private diagnostic artifacts. The private repository's date gate and conflict-safe publisher remain authoritative. Cloudflare builds the website from private `main` after verified data is committed.

A green run may mean no fresh data was available or all windows were already current. Check the final reporting-window gate and the committed dates. Never assign live counts to an older missing date.

To run a manual check, select the daily workflow and **Run workflow**. Uncheck publish for a dry run; it will not commit data or change hourly retry state.
