# Retrieval-only benchmark: 100 cases at 1,000 workers

**The broader benchmark exposes initial-shortlist misses: hybrid contains all expected workers in 88/100 cases, with 88.5% mean case recall.** Baseline coverage is 100% because it exposes all workers. Both runs made zero network attempts and zero paid model calls.

## Files

- [comparison.json](comparison.json): totals, per-category metrics, every missed case, and provenance.
- [hybrid.json](hybrid.json): all 100 bounded shortlists, missing targets, and local timings.
- [baseline.json](baseline.json): all 100 full-roster outputs and timings. This raw file is large because each case preserves the complete 1,000-worker candidate list.
- [Frozen fixture](../../cases/retrieval-100-v1.json): 100 unique requests, context, expected workers, and label rationales; all 1,000 worker names and purposes are supplied explicitly.

## Method

The fixture and network-blocked runner were committed in `d936386` before either run. No query, reference label, or ranking logic was changed after seeing results. Both variants use the existing evaluator and actual prompt builder with the same roster. The hybrid uses the real pinned MiniLM model already on disk; no model download or paid model loop occurs.

There are ten categories with ten cases each. The registry contains 64 hand-specified reference/context workers and 936 structured distractors from 26 task families, 36 fictional entities, and six wording templates. These are more varied alternatives than the earlier seven-template noise roster, but remain synthetic combinations rather than independently authored production histories.

Every case has at least one expected owner; ten multi-worker cases include two or three targets. There are 111 expected-worker occurrences in total. Explicitly excluded or unchanged tasks are not positive targets in this fixture; callback sources and follow-up antecedents are. Empty-target/new-task correctness cannot be judged from shortlist membership and is outside this benchmark.

The runner installs socket guards before importing application/model code, replaces credentials with dummy values, enforces offline model loading, and offers no live-model option. It fails even if an attempted connection is swallowed by application code. All reported semantic runs require successful real local embeddings. It uses temporary synthetic catalogs and does not execute worker actions or the application startup services.

## Results

| Metric | Full-roster baseline | Hybrid |
|---|---:|---:|
| Cases at exactly 1,000 total workers | 100 | 100 |
| Workers shown per case | 1,000 | 8 |
| Mean case target recall | 100% | 88.5% |
| Cases containing every expected worker | 100/100 | 88/100 |
| Retrieved expected-worker occurrences | 111/111 | 99/111 |
| Micro target recall | 100% | 89.19% |
| Mean candidate precision | 0.111% | 12.375% |
| Mean worker-section token proxy | 16,613 | 297.21 |
| Largest worker section, characters | 54,142 | 1,423 |
| Warm local preparation, median | 0.19 ms | 9.90 ms |
| Warm local preparation, p95 | 0.21 ms | 36.75 ms |
| Initial setup in this process | 0.13 ms | 4777.85 ms |
| Network connection attempts | 0 | 0 |
| Paid model calls | 0 | 0 |

The model-visible worker count falls by 99.2%, and the worker-section token proxy falls by 98.21%. That smaller input has a real coverage tradeoff on this harder fixture. Local computation is slower than simply serializing the full roster. The token proxy excludes static system instructions and tool schemas and is not the provider billing tokenizer; no new inference-cost-saving measurement comes from these offline runs.

Mean case recall gives every request equal weight. Micro recall pools the 111 target occurrences, so a multi-worker request contributes more targets. All-target coverage is stricter: one missing worker makes that case incomplete. Candidate precision describes the list, not the correctness of a model decision.

## Coverage by category

| Category | Baseline, all targets present | Hybrid, all targets present |
|---|---:|---:|
| Similar entities and tasks | 10/10 | 10/10 |
| Semantic paraphrases / opaque names | 10/10 | 7/10 |
| Short conversational follow-ups | 10/10 | 9/10 |
| Older workers / irrelevant recency | 10/10 | 10/10 |
| Topic changes | 10/10 | 10/10 |
| Dates, recurrence, and exclusions | 10/10 | 10/10 |
| Multiple requested owners | 10/10 | 9/10 |
| Worker-result callbacks | 10/10 | 10/10 |
| Later steps of existing tasks | 10/10 | 6/10 |
| Long or noisy conversation context | 10/10 | 7/10 |

## Follow-up shortlist-size experiment

An [isolated eight-versus-twenty-slot comparison](shortlist-size-experiment/README.md) on the same 100 cases raises complete coverage from 88/100 to 94/100, with mean recall increasing from 88.5% to 94.5%. It recovers six original misses and uses about 2.60 times the roster text. Both runs are network-blocked. This is parameter exploration on an already examined fixture; the application default remains eight and no paid routing was tested.

## All 12 missed cases

| Case | Expected worker missing from the first shortlist |
|---|---|
| `retrieval100_014` | Case Wren |
| `retrieval100_016` | Case Lark |
| `retrieval100_018` | Case Crane |
| `retrieval100_029` | Case Finch |
| `retrieval100_064` | Dental Cleaning Visit |
| `retrieval100_082` | Case Wren |
| `retrieval100_084` | Case Robin |
| `retrieval100_085` | Case Crane |
| `retrieval100_088` | Car Hire Booking |
| `retrieval100_091` | Case Crane |
| `retrieval100_095` | Train Journey to Bristol |
| `retrieval100_098` | Pediatric Checkup |

`comparison.json` contains each request and its actual candidates. Several misses show crowded lists of similar generated tasks, such as phone subscriptions or dental appointments; opaque names and paraphrases are also involved. These are observations, not an ablation proving a single cause. They identify useful regression cases for future work.

The offline comparison does not run the coordinator, so a missing initial target is not automatically a failed final user request: the assistant could use fallback search. That recovery rate has not been measured here. Conversely, retrieval coverage does not prove correct final dispatch or successful Gmail execution.

## Reproduce with zero paid calls

From the implementation checkout, with dependencies and public model weights already installed, use new output paths:

```sh
.venv/bin/python evaluation/run_retrieval_offline.py --repo ../openpoke-baseline --fixture evaluation/cases/retrieval-100-v1.json --size 1000 --output /tmp/retrieval100-baseline.json
.venv/bin/python evaluation/run_retrieval_offline.py --repo . --fixture evaluation/cases/retrieval-100-v1.json --size 1000 --output /tmp/retrieval100-hybrid.json
.venv/bin/python evaluation/compare_retrieval.py --baseline /tmp/retrieval100-baseline.json --hybrid /tmp/retrieval100-hybrid.json --fixture evaluation/cases/retrieval-100-v1.json --output /tmp/retrieval100-comparison.json
```

The runner refuses to overwrite existing raw outputs. A fresh baseline worktree can be checked out at `openpoke-baseline-v1`; the baseline used here has only documentation changes beyond that tag. Results record the actual commits, source hashes, evaluator/runner hashes, and fixture hash. The hybrid checkout had existing comment/docstring edits; its executable AST was checked against HEAD after removing docstrings and was equal. Those user edits were preserved.

## Limits

Labels and cases are assistant-authored and still need independent review. The cases are synthetic, share workers, and include ten easy callback-source cases; category-level results help expose that mix. One 1,000-worker roster does not establish performance on every roster distribution. The earlier [12-case paid routing comparison](../../REPORT.md#paid-comparison-at-1000-workers) remains separate; its 24/24 result must not be attributed to these 100 cases.
