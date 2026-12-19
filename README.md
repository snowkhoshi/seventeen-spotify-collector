# seventeen-spotify-collector

Hosted collection for SEVENTEEN Spotify stats. The website source, existing collector implementation and historical data remain in the separate private repository.

- Hosted-runner smoke test: reads two public Spotify track pages, verifies exact numeric counts, and never publishes a snapshot.
- Production: 6 PM America/New_York, with hourly retries while a reporting date remains pending.
- Production checkout uses a repository-scoped Actions secret, `SVT_PRIVATE_REPO_TOKEN`. No credentials are committed here.
- The scheduled publisher requires the repository-scoped secret; without that secret it cannot access or publish any private data. After authorization, the first eligible hourly check collects the reporting date. The previous runner remains a fallback until hosted publishing has been verified.

Manual runs are available from the Daily Spotify stream snapshots workflow. Only verified, date-eligible snapshots can publish; skipped or incomplete scans preserve the previously saved date.

All public workflows are limited to scheduled, manual or trusted main-branch events; no pull-request workflow receives production credentials.
