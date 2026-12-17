# Worker discovery: final evaluation

A new **100-case retrieval-only benchmark at 1,000 workers** finds all expected workers in 88/100 hybrid shortlists, with 88.5% mean case recall, while exposing eight workers per turn. It reveals coverage weaknesses hidden by the earlier small fixture. Both new runs made zero network attempts and zero paid model calls.

The separate, earlier **12-case paid routing comparison** matched expected actions in 24/24 hybrid decisions versus 22/24 baseline decisions, using 76.3% fewer provider-measured input tokens. Those routing results have not been rerun on the new 100 cases.

These are results from a small synthetic benchmark, not production accuracy guarantees. This is the current evaluation. The [earlier pilot](PILOT.md), including its post-run rubric changes and provider retries, remains available separately.

## Expanded local retrieval evaluation: 100 cases

The [full benchmark report](results/retrieval-100-v1/README.md) groups the new raw runs, comparison, category scores, and all misses. Its [fixture](cases/retrieval-100-v1.json) was frozen before execution. It supplies an explicit 1,000-worker roster: 64 reference/context workers and 936 structured alternatives from 26 task families. Each of ten categories has ten cases, including paraphrases, similar entities, older workers, follow-ups, topic switches, multiple owners, callback messages, and long context.

| Metric | Full-roster baseline | Hybrid |
|---|---:|---:|
| Cases / total workers | 100 / 1,000 | 100 / 1,000 |
| Workers exposed per case | 1,000 | 8 |
| Mean case target recall | 100% | 88.5% |
| Cases with every expected worker | 100/100 | 88/100 |
| Retrieved expected-worker occurrences | 111/111 | 99/111 |
| Mean worker-section token proxy | 16,613 | 297.21 |
| Warm local preparation, median | 0.19 ms | 9.90 ms |
| Network attempts / paid calls | 0 / 0 | 0 / 0 |

The first shortlist misses a target in 12 cases. Complete coverage is 7/10 for semantic paraphrases, 9/10 for follow-ups, 9/10 for multi-worker requests, 6/10 for workflow-state questions, and 7/10 for long-context cases; other categories have 10/10. No ranking logic, labels, or queries were changed after these results. The smaller prompt has a measurable coverage tradeoff on this fixture, so the earlier 100% retrieval result should not be generalized.

These are positive-owner retrieval cases, not live model decisions or new-task detection tests. Baseline recall is perfect by construction because it shows every name. Automatic fallback recovery was not exercised; an initial miss does not establish final task failure. Labels remain assistant-authored and distractors remain structured synthetic combinations, not independently reviewed production histories. The worker-section token proxy is not billed input usage. Use the network-blocked reproduction commands in the grouped benchmark report.

### Follow-up parameter exploration: eight versus twenty slots

The [shortlist-size experiment](results/retrieval-100-v1/shortlist-size-experiment/README.md) evaluates both sizes on the same 100 requests and 1,000-worker roster. It holds the ranking logic, two recent slots, model, descriptions, and 5,000-character rendering budget fixed. Twenty candidates fit within that character budget in every case. The eight-slot rerun reproduces every original shortlist; no existing eight-slot candidate disappears when the list expands.

| Metric, same 100 cases and 1,000 workers | 8 slots | 20 slots |
|---|---:|---:|
| Cases with every expected worker | 88/100 | 94/100 |
| Mean case target recall | 88.5% | 94.5% |
| Cases missing an expected worker | 12 | 6 |
| Expected-worker occurrences retrieved | 99/111 | 105/111 |
| Mean worker-section token proxy | 297.21 | 773.80 |
| Warm local preparation, median | 9.94 ms | 10.09 ms |
| Network attempts / paid model calls | 0 / 0 | 0 / 0 |

Twenty slots recover six of the original twelve incomplete cases: `retrieval100_018`, `082`, `084`, `088`, `091`, and `098` (all IDs use the `retrieval100_` prefix). Six remain incomplete. [comparison.json](results/retrieval-100-v1/shortlist-size-experiment/comparison.json) preserves those IDs, per-category coverage, and all run settings; the raw eight- and twenty-slot outputs are beside it.

This explores a parameter after the original cases were inspected. It is **not new held-out evidence**, and it does not measure the coordinator's final decision quality with twenty workers. The application default remains eight. No paid calls were made for either run.

### Estimated input cost of twenty slots

The measured change is a **476.59-token increase in the mean worker-section proxy** (773.80 minus 297.21), or 2.60 times the roster text. The proxy is a regex text-size measure, not the provider tokenizer. There is no billed token or inference-cost measurement for this experiment.

For an illustrative estimate, assume the proxy delta equals the billed input-token delta and that every added token is charged at the listed standard uncached Sonnet 4.6 rate of **$3 per million input tokens**. [OpenRouter pricing](https://openrouter.ai/anthropic/claude-sonnet-4.6/pricing), checked December 17, 2026.

```text
Additional input cost per Interaction Agent model call
= 476.59 / 1,000,000 × $3
= $0.00142977
≈ $0.00143, or $1.43 per 1,000 calls
```

This is a conditional estimate, **not a measured increase in total application cost**. Static instructions, tool schemas, history, and worker prompts are separate from the worker-list change. Caching and provider pricing affect input charges; output length and the number of coordinator calls could also change with a larger shortlist. An input-only estimate holds those behaviors fixed and excludes purchase fees. Therefore, a 2.60-times increase in roster text does not imply a 2.60-times increase in the whole bill.

## Additional problems identified and fixed

The additional code changes address two gaps in the original callback/error behavior and a failure mode introduced by the new fallback search. They are evaluated with deterministic control-flow tests, separately from the paid routing-action benchmark below.

### 1. A per-run limit did not bound worker-result callback chains

**Problem:** the original Interaction Agent allows eight iterations per run, but a worker result starts another run. Repeated delegation and callbacks can therefore exceed the protection provided by that single-run limit.

**Implemented fix:** one shared chain follows an initiating request through worker dispatches and result callbacks. Its defaults are 24 model-call attempts, 12 dispatches, and 64 Interaction Agent tool calls. Failed model attempts count; reservations happen before work. Independent requests have separate budgets and batches. The original per-run limit remains.

**Code:** [shared chain budget](../server/work_chain.py#L13); [callback propagation](../server/agents/execution_agent/batch_manager.py#L48); [model-call accounting](../server/openrouter_client/client.py).

**Tests:** [callback cycle stops at the shared budget](../tests/test_work_safeguards.py#L173) simulates a two-dispatch limit and verifies that the next callback stops with exactly one notice. [model budget spans workers and callbacks](../tests/test_work_safeguards.py#L128) exercises the real shared client with fake transport and verifies that worker calls and later callbacks consume the same counter.

### 2. Repeated fallback searches could consume rounds without progress

**Problem:** adding `search_workers` creates a new way for the coordinator to loop: it can repeatedly issue an identical query and receive the same candidates. This is a risk in the new retrieval flow, rather than an existing upstream search feature.

**Implemented fix:** queries are normalized by case/whitespace within one run. The first executes, the second returns the cached result with a warning, and the third stops the chain. Distinct queries remain valid. Later callbacks may search again, but remain subject to the shared chain budget.

**Code:** [Interaction Agent loop](../server/agents/interaction_agent/runtime.py#L145).

**Tests:** [identical searches execute once, then stop](../tests/test_work_safeguards.py#L66) uses three case/whitespace variants, verifies one actual search and three model rounds, and checks the stop reason. [different queries remain allowed](../tests/test_work_safeguards.py#L79) verifies that two genuinely different searches are both executed. [The evaluator interception test](../tests/test_live_evaluator.py) also exercises this guard through the current runtime with fake HTTP responses.

### 3. Iteration exhaustion and internal errors lacked helpful chat feedback

**Problem:** the original loop could reach its iteration limit with only a log warning; exception paths returned an empty response and a raw internal error. The user could be left without a useful completion or explanation.

**Implemented fix:** guarded failures write a sanitized, actionable message into chat, once per chain even when multiple callbacks arrive. Worker completion evidence remains logged. The notice warns that prior actions may have completed; it does not claim to roll them back.

**Code:** [failure handler](../server/agents/interaction_agent/runtime.py#L138); [once-per-chain notice](../server/work_chain.py#L51).

**Tests:** [iteration limit produces a useful reply](../tests/test_work_safeguards.py#L85) verifies a visible failure after eight rounds. [internal errors do not expose raw details](../tests/test_work_safeguards.py#L95) checks that an internal diagnostic is absent from the user reply. [one notice warns about earlier actions](../tests/test_work_safeguards.py#L46) checks both notice deduplication and the partial-completion warning.

### Evidence and scope

The [full offline suite](../tests/run_offline.py) passes **46 tests with zero network attempts and zero OpenRouter calls**; [saved output](results/safeguards-offline.txt) names each regression test. Fake model responses and workers make loop exhaustion, repeated searches, and callback cycles deterministic and inexpensive to reproduce.

The paid comparison runs through the guarded Interaction Agent during normal routing, but does not intentionally trigger every safeguard. Its token/cost changes cannot be attributed to these controls alone. Shared limits live in one process and do not provide a monetary cap, a total deadline, restart persistence, or rollback of an in-flight external action. [SAFEGUARDS.md](SAFEGUARDS.md) gives full behavior and configuration.

## What the earlier paid comparison tests

The original Interaction Agent receives every saved worker name. The hybrid receives up to eight names with short purpose descriptions and can search the complete catalog if needed. Both versions use the same model, synthetic requests, reference labels, worker registry, and evaluator.

The earlier paid fixture, [submission-v1.json](cases/submission-v1.json), was committed before those paid runs. Its labels were authored with coding-assistant help; they are not independently reviewed human-expert ground truth. Baseline outputs never define the correct answer. The development code was not tuned or relabeled after these results.

The registry contains 16 distinct reference workers and 984 deterministically generated distractors at the largest size. The distractors repeat seven topic templates. This measures prompt growth and behavior under controlled distractions; it does not reproduce 1,000 diverse real tasks.

| Setting | Value |
|---|---|
| Model, both versions | `anthropic/claude-sonnet-4.6` |
| Unique cases | 12 |
| Repeats per case and version | 2 |
| Worker count for paid runs | 1,000 |
| Temperature | 0 |
| Maximum output tokens per request | 700 |
| Baseline application commit | `baebf3a9f1a422eec0863c9cf1265daf9f023518` |
| Hybrid application commit | `44afe9977b809d61da91f75f5fc0c345bfa9051c` |

Later submission commits organize documentation and saved evidence; the evaluated server source hash is recorded in each result. Repeats at temperature zero can be highly correlated and are not 24 independent test scenarios.

## Retrieval and routing measure different things

**Retrieval recall** asks whether the shortlist contains the workers needed to understand a request. **Routing correctness** asks whether the Interaction Agent actually delegates to an acceptable set, creates a worker for a new task, or responds without unnecessary delegation when appropriate.

For example, “Pause the weekly digest and leave the daily digest unchanged” requires both workers to be understood, but only the weekly worker should receive an action. A watcher notification can mention an existing worker while requiring only a user-facing reply. The fixture stores these distinctions explicitly in its `action` rules.

The evaluator loads the selected worktree's real prompt builder and actual Interaction Agent runtime. It intercepts worker dispatch and other action tools. Local `search_workers` remains real. Conversation writes are captured in memory. No real Gmail, email sending, reminders, or worker execution occurs.

The scorer checks selected worker names and, where required, the presence of a user reply. It does not judge the full meaning of that reply or whether a downstream task would succeed.

## Paid comparison at 1,000 workers

| Metric | Runnable baseline | Hybrid |
|---|---:|---:|
| Workers exposed per turn | 1,000 | 8 |
| Routing decisions matching expected actions | 22/24 (91.7%) | 24/24 (100%) |
| Unnecessary new workers on reuse/relevance cases | 0 | 0 |
| Provider-measured input tokens, all requests | 1,049,674 | 248,928 |
| Provider-reported inference cost | $3.221172 | $0.806304 |
| Successful model requests | 64 | 60 |
| Unresolved provider/runtime errors | 0 | 0 |
| Median routing duration | 4.91 s | 4.38 s |

Input tokens fell by **76.3%** and observed inference cost by **75.0%**. Combined reported cost was **$4.027476**, excluding credit-purchase fees and real worker execution. Costs include every measured successful request in these runs, including the baseline decisions that mismatched the reference. No case was selectively retried in this comparison.

The baseline's two mismatches were both repeats of `submission_paraphrase`: it contacted `Hotel Reservation Refund` as well as the expected `Lisbon Holiday` worker for a Portugal accommodation-confirmation request. The hybrid selected only `Lisbon Holiday` in both repeats. This is one distinctive failure case, not two independent demonstrations of general superiority.

The hybrid changes both candidate selection and the information shown about candidates. These measurements cannot isolate the contribution of embeddings, descriptions, recency, and fewer names. The duration difference is descriptive; it is not a statistically established speedup.

## Earlier small-fixture retrieval and clean setup

The earlier [standalone hybrid retrieval run](results/submission-hybrid-retrieval.json) contains all 12 cases at 50, 200, and 1,000 workers. At every size it shows eight candidates, with 100% mean target recall and all expected workers present in every case that has an existing target. The baseline's recall is 100% by construction because it shows all names.

At 1,000 workers, the mean roster token proxy falls from 10,998 to 207.5. This fixed regex proxy measures worker-section text; it is not Claude's billing tokenizer and excludes other prompt components. Warm local preparation takes roughly 6.8 ms for hybrid versus 0.17 ms for the standalone baseline run. The router trades a little local computation for a smaller model input.

A fresh clone with a new Python environment passed all 46 deterministic tests with zero network attempts. Pinned dependency installation, `npm ci`, the frontend production build, backend startup/shutdown, and health/meta/history endpoints passed. Public embedding-model download succeeded; real vector inference then passed with socket connections blocked. See [clean-checkout.json](results/clean-checkout.json) for the evidence index.

## Reproduce the earlier small-fixture runs

Follow the [root README](../README.md) to install dependencies and download the public embedding model. Use the same environment and evaluator for both versions:

```sh
.venv/bin/python tests/run_offline.py
git worktree add --detach ../openpoke-baseline openpoke-baseline-v1
.venv/bin/python evaluation/run.py --repo ../openpoke-baseline --fixture evaluation/cases/submission-v1.json --sizes 1000 --output /tmp/baseline.json
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo . --fixture evaluation/cases/submission-v1.json --sizes 50 200 1000 --output /tmp/hybrid.json
```

Create the baseline worktree only if it does not already exist. To rescore the saved paid decisions without calling the model:

```sh
.venv/bin/python evaluation/score.py --input evaluation/results/submission-baseline-live.json --fixture evaluation/cases/submission-v1.json --output /tmp/baseline-score.json
.venv/bin/python evaluation/score.py --input evaluation/results/submission-hybrid-live.json --fixture evaluation/cases/submission-v1.json --output /tmp/hybrid-score.json
```

Optional new paid runs require an OpenRouter key. Add `--live --repeats 2 --max-cost-usd 4` for a baseline run, or a suitable limit for the hybrid. The spending stop uses observed provider usage and is soft: an in-flight request may exceed it. The same setting should be used when comparing output-token or temperature changes.

## Evidence and remaining limits

The [results index](results/README.md) identifies the canonical raw files. They preserve fixture/evaluator hashes, server source hashes, application commits, model identity, selections, replies, token usage, costs, and errors. [SAFEGUARDS.md](SAFEGUARDS.md) explains deterministic checks of repeated searches and shared budgets; the paid comparison does not deliberately exhaust every guard.

Descriptions currently preserve the first worker instruction, which can become stale after a scope change. Exact similarity scoring and keyword ranking still scan the local catalog, so local retrieval grows with worker count even though model-visible context stays bounded. Old-log migration and embedding warmup add cold-start work. Budgets are process-local counts rather than wall-clock deadlines or account-wide spending caps.

The 100-case extension now exposes initial misses. Next, independently review the labels, diagnose those misses, and measure whether fallback search recovers the correct owner on genuinely unseen histories. Full Gmail and reminder execution need separate end-to-end testing.
