# Shortlist size: eight versus twenty

This is an exploratory parameter comparison on the same frozen 100-case fixture and 1,000-worker roster, after its original results were inspected. It is not a new held-out benchmark. The application default remains eight.

| Metric | 8 slots | 20 slots |
|---|---:|---:|
| Cases with all expected workers | 88/100 | 94/100 |
| Mean case recall | 88.5% | 94.5% |
| Expected-worker occurrences retrieved | 99/111 | 105/111 |
| Cases missing a target | 12 | 6 |
| Mean worker-section token proxy | 297.21 | 773.80 |
| Warm local preparation, median | 9.94 ms | 10.09 ms |
| Largest rendered worker section | 1,423 characters | 3,519 characters |
| Network attempts / paid model calls | 0 / 0 | 0 / 0 |

Twenty slots recover six of the original twelve missed cases. The rerun with eight slots exactly reproduced every original candidate list. Every eight-slot list is a subset of its twenty-slot list; no previously covered target was lost.

Only the isolated evaluator's `WorkerRouter` constructor changes size. Ranking logic, purpose descriptions, two recent slots, the pinned embedding model, the 5,000-character rendering budget, and the fixture stay fixed. Twenty candidates actually fit in every case. The harness blocks connections before importing the application and calls the existing network-blocked retrieval evaluator. Application source and the eight-slot production default are not edited.

The worker-section token proxy grows by 2.60 times. This does not imply a 2.60-times increase in total prompt tokens or API cost: system instructions, tool schemas, and conversation history are separate. No paid model decisions, actual inference costs, or fallback-recovery results were measured.

## Evidence and reproduction

- [comparison.json](comparison.json): totals, category breakdown, six recovered IDs, and six remaining misses.
- [slots-8.json](slots-8.json): all eight-slot outputs and timings.
- [slots-20.json](slots-20.json): all twenty-slot outputs and timings.
- [Experiment harness](../../../run_shortlist_experiment.py): parameterizes only the evaluator instance and checks reference reproducibility.

From the implementation checkout, choose an output directory that does not already exist:

```sh
.venv/bin/python evaluation/run_shortlist_experiment.py --repo . --fixture evaluation/cases/retrieval-100-v1.json --reference-eight evaluation/results/retrieval-100-v1/hybrid.json --output-dir /tmp/openpoke-shortlist-size-check
```

These results support a coverage/context-size tradeoff on this synthetic fixture. They do not establish that the coordinator will make better final decisions with twenty candidates. The remaining misses still need ranking/context analysis, and a chosen setting needs genuinely fresh evaluation.
