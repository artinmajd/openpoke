# OpenPoke: bounded worker discovery

[OpenPoke](https://github.com/shlokkhemani/openpoke) is an open-source personal assistant with a FastAPI backend, a Next.js chat interface, persistent execution agents, reminders, and Gmail integration. The Interaction Agent talks with the user and delegates work to those execution agents (workers).

The original Interaction Agent receives every saved worker name on each turn. This take-home branch replaces that full roster with a small, relevant shortlist while preserving access to older workers.

## Start here for the interview review

| Review goal | Open this |
|---|---|
| Understand the fix and follow the code | [Architecture and changed files](docs/ARCHITECTURE.md) |
| Review the additional engineering fixes | [Problems, code, and regression tests](#additional-problems-identified-and-fixed) |
| Assess current results and their limits | [Final evaluation](evaluation/REPORT.md) |
| Inspect the expanded 100-case local benchmark | [Grouped results and every miss](evaluation/results/retrieval-100-v1/README.md) |
| Inspect the expected answers | [100-case retrieval fixture](evaluation/cases/retrieval-100-v1.json) and [12-case paid fixture](evaluation/cases/submission-v1.json) |
| Inspect raw measurements | [Evidence index](evaluation/results/README.md) |
| Run or rescore the tests | [Evaluation instructions](evaluation/README.md) |
| Compare with the original | [Baseline and worktree setup](COMPARISON.md) |

The ready implementation is on this fork's `main` branch. The original and runnable baseline are preserved by tags; the implementation also remains on `agent-retrieval`.

## What changed

The router combines **keyword search, local MiniLM embeddings, and recent dispatch context**. It exposes up to eight workers within a 5,000-character roster budget. Exact worker names and callback sources are protected; short follow-ups can use recent conversation context. A `search_workers` fallback can discover workers outside the first shortlist without reserving slots for unrelated recent workers.

The original JSON roster still owns worker identity. An ignored local SQLite file caches purpose descriptions, recency, and embeddings. Embeddings run on CPU; no vector database service or embedding API is required. If embeddings fail, keyword/context retrieval remains available and semantic search retries after a cooldown. Clearing chat history clears the cache too.

## Additional problems identified and fixed

Beyond roster selection, this submission addresses callback-loop and failure-reporting gaps, and guards against repeated use of the new fallback-search tool. These fixes are implemented in the application and exercised by deterministic tests.

### 1. Worker callbacks could keep restarting the coordinator

The original eight-iteration limit applies to one Interaction Agent run; worker-result callbacks can start new runs. A shared work chain now limits the entire request and its callbacks to **24 model-call attempts, 12 worker dispatches, and 64 Interaction Agent tool calls** by default.

**Code:** [shared chain budget](server/work_chain.py#L13); [callback propagation](server/agents/execution_agent/batch_manager.py#L48). **Tests:** [callback cycle stops at the shared budget](tests/test_work_safeguards.py#L173); [model budget spans workers and callbacks](tests/test_work_safeguards.py#L128).

### 2. The fallback-search tool could repeat the same query without progress

Within a run, the first normalized query executes, the second identical query reuses its result with a warning, and the third stops the chain. Different queries remain allowed. This prevents a failure mode introduced by the new search tool; it is not a claim that upstream already had that tool.

**Code:** [Interaction Agent loop](server/agents/interaction_agent/runtime.py#L145). **Tests:** [identical searches execute once, then stop](tests/test_work_safeguards.py#L66); [different queries remain allowed](tests/test_work_safeguards.py#L79).

### 3. Stops and internal failures could leave the user without a useful explanation

The Interaction Agent now writes a sanitized stop message, at most once per chain, including for iteration exhaustion and internal errors. It warns that earlier actions may already have completed before the user retries.

**Code:** [failure handler](server/agents/interaction_agent/runtime.py#L138); [once-per-chain notice](server/work_chain.py#L51). **Tests:** [iteration limit produces a useful reply](tests/test_work_safeguards.py#L85); [internal errors do not expose raw details](tests/test_work_safeguards.py#L95); [one notice warns about earlier actions](tests/test_work_safeguards.py#L46).

**Validation:** the full 46-test suite passes with network connections blocked. These tests verify control flow and error reporting; the paid routing comparison does not deliberately exhaust every guard. See [safeguard behavior and remaining limits](evaluation/SAFEGUARDS.md) and [saved offline output](evaluation/results/safeguards-offline.txt). These are process-local operation budgets, not dollar caps or wall-clock deadlines.


## Review and test without API keys

The clean setup was verified with **Python 3.12 and Node 22**. From this branch's checkout:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r server/requirements-retrieval-lock.txt
.venv/bin/python tests/run_offline.py
```

All **46 tests pass with zero network attempts**. The runner substitutes dummy credentials, blocks connections before test discovery, and simulates model responses and worker actions. No OpenRouter account or Gmail connection is needed.

To evaluate real local semantic retrieval, download the pinned public model once, then run the saved cases:

```sh
.venv/bin/python -m server.services.execution.prepare_embeddings
.venv/bin/python evaluation/run_retrieval_offline.py --repo . --fixture evaluation/cases/retrieval-100-v1.json --size 1000 --output /tmp/openpoke-retrieval100-hybrid.json
```

The download transfers public model files only. Subsequent embedding inference was also verified with socket connections blocked. Model/cache files live under ignored `server/data/`.

## Compare with the baseline

`openpoke-original` preserves exact upstream code. `openpoke-baseline-v1` adds model/API setup compatibility changes and reproducibility files, with original routing behavior. Use the same evaluator and fixture for both; do not copy evaluation code into the baseline. See [COMPARISON.md](COMPARISON.md) for separate app ports and worktrees.

If a baseline checkout does not already exist:

```sh
git worktree add --detach ../openpoke-baseline openpoke-baseline-v1
```

Then run:

```sh
.venv/bin/python evaluation/run_retrieval_offline.py --repo ../openpoke-baseline --fixture evaluation/cases/retrieval-100-v1.json --size 1000 --output /tmp/openpoke-retrieval100-baseline.json
```

The new [100-case local retrieval benchmark](evaluation/results/retrieval-100-v1/README.md) uses 1,000 workers and no network or paid model calls. It exposes eight workers per case, with all expected targets present in **88/100 cases** and **88.5% mean case recall**. All 12 misses and category scores are saved. This broader result qualifies the earlier small-fixture coverage result; it is not a new routing-accuracy or API-cost measurement.

### Eight versus twenty slots

The [isolated shortlist-size experiment](evaluation/results/retrieval-100-v1/shortlist-size-experiment/README.md) varies only the evaluator's shortlist size. The ranking logic, two recent slots, 5,000-character roster budget, embedding model, and cases remain fixed. The eight-slot rerun exactly reproduced every original candidate list.

| Metric, same 100 cases and 1,000 workers | 8 slots | 20 slots |
|---|---:|---:|
| Cases with every expected worker | 88/100 | 94/100 |
| Mean case target recall | 88.5% | 94.5% |
| Cases missing an expected worker | 12 | 6 |
| Expected-worker occurrences retrieved | 99/111 | 105/111 |
| Mean worker-section token proxy | 297.21 | 773.80 |
| Warm local preparation, median | 9.94 ms | 10.09 ms |
| Network attempts / paid model calls | 0 / 0 | 0 / 0 |

Twenty slots recover **six of the twelve initial misses**, with about **2.60 times the worker-roster text**. This is exploratory tuning on an already examined synthetic fixture, not fresh held-out validation. Final coordinator decisions and fallback recovery were not measured. **The application still defaults to eight slots.**

**Illustrative additional input cost, not measured billing:** the mean roster proxy grows by 476.59 tokens. If that proxy approximates the increase in billed tokens, at Sonnet 4.6's listed standard **$3 per million uncached input tokens**, the estimate is **$0.00143 extra per Interaction Agent model call**, or **$1.43 per 1,000 calls**. [OpenRouter pricing](https://openrouter.ai/anthropic/claude-sonnet-4.6/pricing), checked December 17, 2026. This does not multiply the whole bill by 2.60: system/tool/history text and worker calls are separate; caching, provider rates, output length, and the number of calls can change the actual cost.

### Earlier paid routing comparison

The earlier saved paid comparison uses **12 cases, twice each, at 1,000 workers**. Expected actions were frozen before execution; baseline choices are not ground truth. Both variants use Claude Sonnet 4.6 through their actual Interaction Agent loop. Worker execution, email operations, and conversation writes are simulated.

| Metric | Runnable baseline | Hybrid |
|---|---:|---:|
| Workers shown per turn | 1,000 | 8 |
| Routing actions matching expectations | 22/24 | 24/24 |
| Provider-measured input tokens | 1,049,674 | 248,928 |
| Observed inference spend | $3.221172 | $0.806304 |
| Provider errors | 0 | 0 |

This run used 76.3% fewer input tokens and 75.0% less inference spend. It is a small synthetic comparison: 16 distinct reference workers and 984 templated distractors. Labels are assistant-authored and not independently expert-reviewed. Two repeats do not establish production accuracy or statistically proven latency improvements. The hybrid also adds purpose descriptions, so this comparison does not isolate selection from richer metadata. Cost excludes real worker execution and credit-purchase fees.

Raw measurements and provenance are in [evaluation/results/submission-comparison.json](evaluation/results/submission-comparison.json), `submission-*-live.json`, and `submission-*-scored.json`. Clean installation, frontend production build, backend startup, and local inference evidence are indexed in [clean-checkout.json](evaluation/results/clean-checkout.json). The [final evaluation](evaluation/REPORT.md) explains the current results. The [earlier pilot](evaluation/PILOT.md) remains separate, including its post-run rubric revisions.

To recompute a saved score:

```sh
.venv/bin/python evaluation/score.py --input evaluation/results/submission-hybrid-live.json --fixture evaluation/cases/submission-v1.json --output /tmp/openpoke-hybrid-score.json
```

The new local runner blocks network connections and exposes no live-model option. Optional paid reproduction of the earlier routing benchmark uses `evaluation/run.py` and is documented in the [evaluation instructions](evaluation/README.md#optional-new-paid-runs). The 100-case offline results do not measure new model-routing accuracy or billed API-cost savings.

## Run the app

After installing the backend dependencies above:

1. Copy `.env.example` to `.env` and add an OpenRouter key. Add Composio credentials to use Gmail; keep credentials out of tracked files.
2. Run `.venv/bin/python -m server.services.execution.prepare_embeddings` once. Without the model, keyword/context fallback remains available.
3. Run `npm ci --prefix web`.
4. Start the backend: `.venv/bin/python -m server.server --host 127.0.0.1 --port 8001`.
5. In another terminal, start the frontend: `npm run dev --prefix web -- --hostname 127.0.0.1 --port 3000`.
6. Open [localhost:3000](http://localhost:3000). For email workflows, connect Gmail under **Settings → Gmail**.

The web app reads the shared `.env`; set `PY_SERVER_URL=http://127.0.0.1:8001` if needed. Run only one Gmail-connected backend at a time, because each starts its own watcher and reminder scheduler.

`OPENPOKE_WORKER_SHORTLIST_SIZE` (1–20, default 8) and `OPENPOKE_WORKER_RECENT_SLOTS` (default 2, capped at half the shortlist) configure selection. Restart the backend after configuration or code changes.

## Where to read the code

- `server/agents/interaction_agent/agent.py`: replaces full-roster rendering in prompt preparation.
- `server/services/execution/retrieval.py`: local cache, keyword/vector fusion, recency, and bounded rendering.
- `server/agents/interaction_agent/tools.py`: fallback search and dispatch metadata.
- `server/work_chain.py` and the agent runtimes: shared budgets, repeated-search handling, and helpful stop notices.
- `tests/`: deterministic regression cases. `evaluation/cases/`: saved reference labels. `evaluation/run.py` and `score.py`: measurement and action scoring.

Remaining limits: descriptions come from the first worker instruction and can become stale; old-roster migration and embedding warmup add cold-start work; exact vector search is linear in roster size; budgets are process-local operation counts, not wall-clock or account-wide spending limits. Routing tests do not prove Gmail delivery or full task completion. These limits are explicit follow-up work rather than hidden accuracy guarantees.

MIT — see [LICENSE](LICENSE).
