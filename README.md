# seventeen-spotify-collector

Hosted collection for SEVENTEEN Spotify stats. The website source, existing collector implementation and historical data remain in the separate private repository.

- Hosted-runner smoke test: reads two public Spotify track pages, verifies exact numeric counts, and never publishes a snapshot.
- Production: 6 PM America/New_York, with hourly retries while a reporting date remains pending.
- Production checkout uses a repository-scoped Actions secret, `SVT_PRIVATE_REPO_TOKEN`. No credentials are committed here.
- The scheduled publisher remains disabled until the hosted runner and its private-repository connection are verified. The current runner remains the fallback.

All public workflows are limited to scheduled, manual or trusted main-branch events; no pull-request workflow receives production credentials.
