# Earlier worker discovery pilot

This is the earlier pilot, retained with its original results and rubric history. Start with [the current evaluation](REPORT.md) for the final submission results. Subsequent safeguards are documented in [SAFEGUARDS.md](SAFEGUARDS.md). A separate comparison on new, predeclared cases exercises the current runtime; its raw measurements are indexed in [results/submission-comparison.json](results/submission-comparison.json) and the README. The live measurements below predate the safeguards.

## What changed

The Interaction Agent now receives at most eight workers and a 5,000-character escaped roster section, rather than every name. Names remain in the original JSON roster. A local SQLite sidecar caches a short purpose (from the first saved instruction), last-dispatch time, and embeddings. It is not a vector-search server. Old names-only rosters are migrated lazily without altering their identities or execution histories.

The router combines BM25-style keyword ranking and exact cosine similarity over normalized local MiniLM embeddings with reciprocal-rank fusion. Exact full-name mentions and source workers in internal completion messages are protected. Up to two recently dispatched workers are retained for follow-ups. Short or referential queries also use a bounded recent conversation tail. A `search_workers` tool can query the entire catalog if the first shortlist misses an owner. It returns another bounded shortlist; it never creates or executes a worker.

Embeddings run on CPU using `sentence-transformers/all-MiniLM-L6-v2`, pinned to revision `c9745ed1d9f207416be6d2e6f8de32d1f16199bf`. Worker vectors are cached by content and model fingerprint; query vectors have a bounded in-memory cache. Chat turns load only local model files. The explicit setup command downloads public model weights, not worker text. If weights or dependencies are unavailable, retrieval falls back to keyword/context ranking and reports `semantic_available=false` in the selection metadata. It never expands to the unbounded full roster as a fallback.

## Saved evidence

- `cases/routing.json`: 18 conversational/routing cases, including two requests for new workers.
- `cases/semantic-stress.json`: 11 additional cases, including opaque worker names, paraphrases, similar people, and one recency-only follow-up. Ten cases have an existing target.
- `cases/routing-actions.json`: versioned action-scoring rubric.
- `results/*-retrieval.json` and `results/*-stress.json`: per-case retrieval evidence and summaries at 50, 200, and 1,000 workers.
- `results/baseline-live.json`, `hybrid-live.json`, `hybrid-live-retry.json`: raw paid-model routing probes, request counts, selected names, usage, cost, and errors.
- `results/baseline-scored.json`, `hybrid-scored.json`: final routing-action scores.
- `results/unit-tests.txt`: regression-test output.

The same external evaluator loads each worktree's actual prompt builder. Baseline application commit is `baebf3a9f1a422eec0863c9cf1265daf9f023518`; the original upstream commit remains `5b5f635935a64ab37884c025d70abb0ed731c094`. Every result stores application revision/source hash, fixture/evaluator hashes, model and machine details. Evaluation uses temporary catalogs and synthetic worker histories, never the real roster or inbox. Both live probes use the same development Python environment and Claude Sonnet 4.6 through OpenRouter.

## Main results at 1,000 workers

| Metric | Runnable baseline | Hybrid |
|---|---:|---:|
| Workers exposed per turn | 1,000 | 8 |
| Mean target recall, 16 reuse/relevance cases | 100% | 100% |
| All targets present in shortlist | 100% | 100% |
| Mean roster token proxy | 11,002 | 204.8 |
| Warm local prompt preparation, median | 0.16 ms | 6.83 ms |
| First-query preparation with document vectors cached, median | 0.16 ms | 12.60 ms |
| Live routing actions correct, rubric v2 | 18/18 | 18/18 |
| Live unnecessary creation on reuse cases | 0 | 0 |
| Actual live prompt tokens, all routing requests | 422,439 | 92,103 |
| Provider-reported inference cost | $1.303422 | $0.308904 |
| Median live routing probe duration | 2.96 s | 2.32 s |

This is 99.2% fewer exposed worker names, about 98.1% less roster text by the fixed tokenizer proxy, 78.2% fewer provider-measured input tokens, and 76.3% lower reported inference cost for these probes. The local router adds computation; it does not beat full-roster serialization in local preparation time. Its benefit is reducing what is sent to the model while preserving relevant workers. These costs exclude OpenRouter credit-purchase fees and any full worker execution.

Three initial hybrid probes returned HTTP 429. Only those three were retried successfully; both initial failures and retry outputs remain saved. The final comparison uses one completed probe per case. Initial hybrid error rate was 3/18; final unresolved errors were zero. This is a one-repeat pilot, not a statistically established accuracy or latency improvement.

## Ablations: harder semantic stress set, 1,000 workers

| Retrieval strategy | Target recall (10 existing-target cases) |
|---|---:|
| Keyword ranking | 20% |
| Vector ranking | 90% |
| Recency | 10% |
| Hybrid + recency | 100% |

Each ablation retains common exact-full-name/source protections and short-query transcript handling. Keyword/vector ablations omit dispatch-recency slots. The recency ablation uses recent workers then deterministic filler, without keyword/vector ranking. The vector miss is the follow-up with no transcript; dispatch recency supplies the missing reference. This small designed set demonstrates complementary mechanisms, not general superiority on real user traffic. The initial conversational set is easier: keyword, vector, and hybrid all achieve full target recall there.

## Scoring correction and limitations

Retrieval relevance and correct actions are different labels. Version 1 of the raw live evaluator incorrectly required delegation to both weekly and daily summary workers when the request was to pause only the weekly one, required a worker dispatch for an informational email notification, and rejected clarification of a vague new-domain request. The v2 action rubric fixes these semantic errors without changing model outputs or application routing. Raw v1 `live_route_accuracy` values are therefore not the final action scores. The final scorer is separately saved, tested, and reproducible; this correction is disclosed rather than silently replacing the original files.

The baseline inherently has perfect candidate recall because it shows everything. Recall preservation and prompt reduction are the primary success criteria. Candidate precision is label-relative, not a human judgment that every other worker is irrelevant. New-task cases are excluded from retrieval-recall denominators; the live action rubric evaluates creation or clarification separately. Cached-query timing is reported separately from the first encoding of a query, and cold model/index setup time is in each JSON result.

Fixtures are small, English, synthetic, and largely use templated distractors. The opaque-name stress set specifically tests using stored purpose information; baseline names alone cannot communicate those purposes. Do not attribute that information advantage solely to vector search. Split labels are supplied for future development/holdout runs; current reports include both splits, so they are not an untouched external test set. No thresholds were tuned against the stress results. We have not validated real Gmail workflows, end-to-end task success, or large-scale multiuser operation here.

Purposes currently retain the first instruction, so later scope changes may require a future metadata-refresh policy. Recent workers are single-user dispatch context, not full conversation ownership. More than eight simultaneously relevant workers require additional discovery/delegation steps. Overlong legacy names may be omitted to enforce the character budget. Existing JSON roster concurrency limitations remain upstream behavior. A fallback search is a recovery opportunity, not proof that every missed worker will be recovered.

## Reproduce

From the development worktree:

```sh
.venv/bin/python -m unittest discover -s tests -v
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo ../openpoke-baseline --output evaluation/results/baseline-retrieval.json
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo . --output evaluation/results/hybrid-retrieval.json
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo . --mode keyword --fixture evaluation/cases/semantic-stress.json --output evaluation/results/keyword-stress.json
```

Use `--mode vector`, `--mode recent`, or `--mode hybrid` for the other stress comparisons. Live requests cost money and require an OpenRouter key in the selected worktree's ignored `.env`:

```sh
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo ../openpoke-baseline --sizes 1000 --live --output evaluation/results/baseline-live.json
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo . --sizes 1000 --live --output evaluation/results/hybrid-live.json
.venv/bin/python evaluation/score.py --input evaluation/results/baseline-live.json --output evaluation/results/baseline-scored.json
.venv/bin/python evaluation/score.py --input evaluation/results/hybrid-live.json --retries evaluation/results/hybrid-live-retry.json --output evaluation/results/hybrid-scored.json
```

For a fresh run, omit old retry files unless they correspond to that run's failed cases. The evaluator makes at most four routing iterations per case, with bounded retries for transient API errors. All action tools are intercepted: this tests routing decisions, not Gmail operations. An empty `selected` list can be the correct action for a notification or clarification.
