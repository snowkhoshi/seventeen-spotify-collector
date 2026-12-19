# seventeen-spotify-collector

Hosted collection for SEVENTEEN Spotify stats. The website source, existing collector implementation and historical data remain in the separate private repository.

- Hosted-runner smoke test: reads two public Spotify track pages, verifies exact numeric counts, and never publishes a snapshot.
- Production: once daily at 6 PM America/New_York. The daily job enables the separate `retry.yml` hourly schedule only if either dataset is still pending. After both reporting dates are verified on the private main branch, the retry workflow is disabled through GitHub's Actions API until another daily run needs it. Already-current datasets and unchanged first-track probes skip the full scan. No runner sleeps between attempts.
- Production checkout uses a repository-scoped Actions secret, `SVT_PRIVATE_REPO_TOKEN`. No credentials are committed here.
- The scheduled publisher requires the repository-scoped secret; without that secret it cannot access or publish any private data. After authorization, the 6 PM daily run or an enabled retry collects the reporting date. The previous runner remains a fallback until hosted publishing has been verified.

Manual runs are available from the Daily Spotify stream snapshots workflow. Only verified, date-eligible snapshots can publish; skipped or incomplete scans preserve the previously saved date.

All public workflows are limited to scheduled, manual or trusted main-branch events; no pull-request workflow receives production credentials.
