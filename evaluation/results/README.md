# Saved evaluation evidence

Start with the [current evaluation report](../REPORT.md). The new grouped retrieval benchmark and earlier paid routing comparison answer different questions; their files are listed separately below.

## Expanded local retrieval — start here for the 100-case benchmark

The [retrieval-100-v1 folder](retrieval-100-v1/README.md) groups the new results in one place: `baseline.json`, `hybrid.json`, and `comparison.json`. All 100 cases use exactly 1,000 workers; network attempts and paid model calls are zero. Hybrid has all targets in 88/100 cases, with 88.5% mean target recall. All 12 misses are preserved.

## Earlier paid routing comparison — 12 cases, two repeats

| File | What it contains |
|---|---|
| [submission-comparison.json](submission-comparison.json) | Side-by-side totals, setup, hashes, and limitations. |
| [submission-baseline-live.json](submission-baseline-live.json) | All 24 baseline decisions and provider usage. |
| [submission-hybrid-live.json](submission-hybrid-live.json) | All 24 hybrid decisions and provider usage. |
| [submission-baseline-scored.json](submission-baseline-scored.json) | Baseline action scores, including both mismatches. |
| [submission-hybrid-scored.json](submission-hybrid-scored.json) | Hybrid action scores for both repeats of every case. |
| [submission-baseline-retrieval.json](submission-baseline-retrieval.json) | Baseline prompt preparation and candidate coverage at 1,000 workers. |
| [submission-hybrid-retrieval.json](submission-hybrid-retrieval.json) | Real local retrieval at 50, 200, and 1,000 workers. |
| [clean-checkout.json](clean-checkout.json) | Index of fresh installation, build, startup, and local-inference evidence. |
| [clean-checkout-tests.txt](clean-checkout-tests.txt) | 46 tests passing with zero connection attempts in a fresh environment. |
| [clean-checkout-build.txt](clean-checkout-build.txt) | Successful frontend production build. |
| [clean-checkout-local-embeddings.json](clean-checkout-local-embeddings.json) | Real vector inference with connections blocked. |
| [safeguards-offline.txt](safeguards-offline.txt) | Latest local offline regression output. |

Labels are in [submission-v1.json](../cases/submission-v1.json), frozen before the paid runs. Use the report's explicit fixture argument when rescoring; the default older fixture intentionally has a different hash.

## Earlier experiments

The unprefixed `baseline-live`, `hybrid-live`, retry, and scored files belong to the [earlier pilot](../PILOT.md). Their reference actions were revised after results, which is disclosed there. They are not the current headline comparison.

Files named `*-stress.json` and the older retrieval/ablation outputs test mechanisms such as paraphrases and opaque names. They support design discussion but do not establish performance on representative production data. `unit-tests.txt` is an earlier test snapshot; the current clean-checkout and safeguard outputs contain 46 tests.
