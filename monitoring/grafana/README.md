# CryptoPulse operational dashboard

This directory preserves the owner-accepted dark Business Charts dashboard for the Grafana Cloud Free monitoring pilot (#1268). CryptoPulse is an AI-generated demonstration and archive, not investment research, advice, recommendations or trading signals.

## Configuration

- `operational-health.json`: classic Grafana dashboard JSON; accepted design V3, UID `cryptopulse-operations-v3`. The export omits Grafana's instance-local numeric ID and resets the saved version for import.
- Folder: CryptoPulse Monitoring (`cryptopulse-monitoring`).
- Dependency: Business Charts (`volkovlabs-echarts-panel`), tested with 7.3.0.
- Data sources: `grafanacloud-prom` (Prometheus), `grafanacloud-logs` (Loki), `grafanacloud-infinity` (Infinity), `bg2k6opt3p5oge` (existing GitHub data source, GitHub Actions Reliability). These are references, not credentials.
- Site check: existing Synthetic Monitoring check 6318. Alert rules, notification routes, check settings and credentials are managed separately and are not exported here.
- Default range: last seven days, UTC; automatic refresh every 30 minutes; open with `?theme=dark`.

## Restore or update

1. Ensure the listed plugin and existing data sources are available; map data source UIDs if importing into a different instance. Do not embed credentials in dashboard JSON.
2. In Grafana, use Dashboards > New > Import and upload the JSON. Choose CryptoPulse Monitoring; retain the UID when restoring the canonical dashboard. For a non-destructive test import use a different UID and title. Alternatively use POST /api/dashboards/db with the JSON as the dashboard member, the existing folder UID and the appropriate overwrite/version handling.
3. Open in dark mode. Verify current probe time, exact receipt slots and checked-at time, publication evidence cutoff, both reliability series, scientific report date and alert counts. Check unknown states when data is unavailable. The hidden UTC window variables are dynamic; their saved selections are not current evidence.
4. Review future dashboard changes through Git, keep the exported configuration aligned with the accepted live design, and restore an earlier committed version if needed. Do not provision a second monitoring service or introduce automated deployment merely to maintain this file.

## Current limitations

The dashboard is an operational view, not scientific qualification. Dispatch and source promotion remain distinct proxy measurements; the isolated ingestion card checks exact on-time artifact metadata for the two previous completed UTC hours. It is not independent validation of receipt bytes or trusted-main promotion. Stale or invalid metadata and API failures must remain unknown, not confirmed missing ingestion. Public GitHub API rate limits remain possible; the card adds two requests per dashboard refresh (four per hour per active browser at the default refresh rate). The alert summary reports firing/pending Grafana instances, not proof that every rule has evaluated. The baseline projection is conditional on future qualifying pairs. #1268, #564 and #660 remain open. Actual browser import into a separate instance has not been tested; the export preserves the accepted live dashboard definition.
