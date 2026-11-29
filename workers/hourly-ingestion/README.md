# CryptoPulse hourly ingestion trigger (#564)

**Status: hourly GitHub-dispatch operation observed 21–28 November 2026;
Cloudflare-side schedule and log reconciliation remain unverified.** This
document does not authorise new credentials, live scheduling changes or
publication cutover. Issue #561 governs publication separately.

## Runtime contract

- One Worker, **scheduled handler only**; `wrangler.toml` declares `7 * * * *` UTC.
- The slot derives from Cloudflare's `scheduledTime`, not handler arrival time. Expired
  (`>= :30`), early or malformed events do not dispatch.
- `GITHUB_DISPATCH_TOKEN` must be a dedicated, repository-restricted GitHub credential
  with only the minimum Actions-write access needed for workflow dispatch. It is an
  encrypted Cloudflare secret; it must never be committed, displayed or logged.
- Requests are hard-coded to `8ft0-ai/crypto-pulse`,
  `ingest-crypto-sources.yml`, ref `main`, and exact two-input payload.
- One POST only. Timeout or uncertain acceptance is **not retried**; this is deliberate
  fail-closed behaviour and may reduce measured delivery reliability. A successful HTTP
  204 proves dispatch acceptance only, not validated ingestion.
- A bounded run-list lookup can attach a unique contemporary run ID. Otherwise the receipt
  remains `dispatch-accepted-run-pending`, to be reconciled after the event. It must never
  trigger a second dispatch.
- Existing workflow concurrency serialises hour checks; a per-hour Actions artifact named
  `crypto-hour-accepted-YYYYMMDDTHH` is emitted **only after** `valid-ok` validation,
  matching capture time, snapshot commit and immutable publication-intent
  upload. Under source-only mode the rolling PR push is skipped and a
  separately gated source-only job performs protected-main promotion.
  Duplicate, ambiguous or incomplete artefact reads fail closed.
- Rolling PR editing is best-effort after source provenance is durable; its outcome is
  recorded in the acceptance receipt. It is **not** publication authority.
- Externally dispatched ingestion is excluded from the old hourly-report
  publication gate. The ingestion workflow now has bounded workflow_dispatch
  only, with no competing GitHub hourly cron.

## Operational and rollback checks

```sh
node --test workers/hourly-ingestion/worker.test.mjs
./tools/dev/cp-dev check
```

Before any separately authorised scheduling change, verify one primary
scheduler, token scope, Cloudflare quota/log retention, Actions usage,
off-switch and no credential exposure. Do not dispatch a live run merely
to test a source-only PR.

## Seven-day operational acceptance — PARTIAL

For 21–27 November, 167 of 168 expected hourly GitHub ingestion workflows
succeeded; no ingestion run exists for 25 November 16:00 UTC. This does not
prove the frozen requirement of **160/168** unique valid-ok receipts uploaded
by **:30 UTC** (using GitHub artefact server `created_at`, not
`receipt_prepared_at_utc`), nor prove zero duplicates or exact Cloudflare
dispatch reconciliation. The existing window is retained; no automatic
replacement trial is authorised.

For each slot, reconcile the Cloudflare log record (`intended_hour_utc`,
`correlation_id`, outcome), a GitHub workflow run ID and attempt (including failed,
cancelled and queued runs), its immutable source-intent identity and the accepted-hour
artifact's JSON and server timestamp. Verify the snapshot bytes' SHA-256, snapshot commit,
source quality and source observation hour. Do not count HTTP 204, an unreconciled run,
a retry, a rolling PR, a degraded snapshot or later backfill as an on-time accepted hour.

Pass criteria: **at least 160 of 168** expected hours accepted by the deadline, **zero**
duplicate accepted hours; distinguish missed, delayed, refused, failed, cancelled and
ambiguous outcomes. Preserve and export Cloudflare logs before they expire (target days 2,
4, 6 and 7), reconcile GitHub workflow/artifact receipts, verify no unintended publication,
and record actual cost, permissions and failure receipts.

Rollback only with separate authority: stop Cloudflare Cron, reconcile ambiguous/in-flight
runs, restore the original GitHub schedule if needed, and verify only one primary scheduler.
Keep #564 open until the seven-day and rollback gates have actual evidence.
GitHub-only operations are not independent Cloudflare scheduler acceptance.
