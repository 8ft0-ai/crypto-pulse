---
name: cryptopulse-recovery
description: Triage missing CryptoPulse hourly captures, failed source promotion, or daily report coverage gaps in 8ft0-ai/crypto-pulse. Verify retained original evidence and, when authorised, prepare a source-only recovery PR. Not for token rotation, report rewriting, baseline analysis, or merging.
---

# CryptoPulse source recovery

Recover genuine, contemporaneous hourly source evidence without rewriting any published report. Start read-only. A request to diagnose a gap does not authorise a recovery PR; an authorised recovery PR does not authorise merge, deployment, workflow dispatch, credential or permission changes.

## 1. Identify the gap

- Read the current repository guidance in `AGENTS.md`. Resolve GitHub `main` to an exact commit. Record the intended observation slot as a canonical UTC hour; the snapshot path uses Sydney local time and can fall on the next date.
- Check the frozen report's coverage and cutoff, the source tree, run and job records, accepted-hour receipts, publication intents, retained branches and existing PRs. A green daily-report run is not evidence of complete ingestion. Separate a capture failure, a promotion failure, and a capture that became available after the report's cutoff.
- **Already on main, identical**: report that the source is already archived. Do not create a duplicate PR or rewrite historical coverage.
- **No original evidence, expired/incomplete evidence, or conflicting bytes**: distinguish missing from unverified. Stop before staging anything; keep the gap explicit. Never fill it with later prices, candles, interpolation, or a new capture.
- **Original capture retained but missing from main**: continue to evidence verification. Reuse an existing matching recovery candidate rather than creating another.

## 2. Verify the original observation

Use the original run/attempt, its accepted-hour receipt, immutable publication intent and snapshot payload, and authoritative workflow run metadata. Verify the downloaded artifact digests against GitHub's recorded digests where supplied. Verify exact snapshot bytes and SHA-256 across the payload, receipt and intent, and compare to the retained Git blob where available. Record the observation hour and actual capture time separately.

Run the repository's `scripts/trusted_hourly_source.py` and config pinned to the original workflow revision, with `--intent`, `--receipt`, `--source-run`, `--snapshot`, `--config` and `--output`. Require that the validator accepts the run identity, canonical hour, source path and quality. Do not substitute a green job or a manually reconstructed receipt for validation. Record retention deadlines if they matter.

## 3. Prepare and validate a source-only candidate

- On a freshly resolved `main`, check for both path conflicts and another file claiming the same UTC hour. Keep the published report unchanged; record its Git blob before and after validation.
- If recovery preparation is authorised, stage only the byte-identical snapshot on a new recovery branch or use the existing matching candidate. Never repurpose the ingestion automation branch. Verify the final diff adds only the intended source JSON and the Git blob matches the original. Open a draft PR with the source run, evidence references, checksums, base, scope and remaining gates. Never attach credentials or private download links.
- Verify required GitHub PR checks for the exact head and obtain independent read-only review under applicable authorisation. If `main` advances, recheck duplicate-hour and report invariants and validate the proposed merge against the current base. Prefer testing GitHub's exact merge preview with full Git history. Label a local run of the CI commands as local validation, never as a new GitHub Actions pass.
- Stop before protected-main promotion. Report what is ready, what is still required and the exact reviewed head. Do not bypass branch protections or use a production workflow to publish a manually prepared candidate.

## Report back

Give the UTC slot, disposition, evidence links, candidate/CI/review status, and whether the published report is unchanged. Useful dispositions: **already archived**, **recovery candidate prepared**, **missing original evidence**, **hold: provenance/conflict**, or **awaiting separate approval**.

Two useful precedents: [the 7 Dec 2026 14:00 UTC source-only candidate](https://github.com/8ft0-ai/crypto-pulse/pull/1076) preserves the [frozen 23/24 report](https://github.com/8ft0-ai/crypto-pulse/pull/1072/files); the earlier [0/24 report](https://github.com/8ft0-ai/crypto-pulse/pull/1024/files) must not be reconstructed from later data. The [Stage 4A runbook](../../../docs/stage4a-retrospective-recovery.md) is scoped to its original 25-record set, not a general approval or fallback. [Issue #660](https://github.com/8ft0-ai/crypto-pulse/issues/660) governs baseline analysis separately.
