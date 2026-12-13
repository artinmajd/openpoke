# Worker routing evaluation

One canonical fixture and evaluator are used for all worktrees; do not maintain independent copies. `--repo` selects the application code to import. The original and pinned runnable baseline remain unchanged.

The saved cases distinguish development and holdout splits, exact people, paraphrases, old workers, follow-ups, multiple targets, new tasks, source updates, and topic switches. Synthetic distractors expand each roster deterministically. Expected workers are labels, never part of the routing prompt. Descriptions represent the worker's first saved instruction and are supplied identically to the evaluation environment; baseline prompt construction does not use them, matching its actual behavior.

Retrieval metrics: target recall, all-target coverage, candidate precision, number of exposed workers, candidate-section characters and a consistently labeled tokenizer proxy, full-prompt proxy size, cold setup time and warm p50/p95 prompt preparation latency. A full-roster baseline has perfect recall by construction; matching that recall with a bounded shortlist is the aim. A shortlist is not an LLM routing decision. No accuracy, duplicate-creation or API-cost claim is inferred from retrieval alone.

Optional live evaluation intercepts interaction tools: no Gmail access, email sending, worker execution, reminders, or real conversation logs. It measures the Interaction Agent's selected names across its tool loop, unnecessary creation on reuse cases, and correct new-worker routing. Actual provider usage/cost is recorded if returned; absent fields stay null. It uses synthetic text only. It must be requested explicitly with `--live` and has bounded iterations/cases. Judge latency separately from local retrieval.

No real inbox content, credentials, or production worker state belongs in fixtures/results. Baseline runtime data must not be overwritten. Unit tests use temporary files and injected embeddings. Real local embedding evaluation is reported separately; a fake embedding is never called evidence of semantic quality.

Final measurements and limitations are in `REPORT.md`. Use `score.py` with the saved `routing-actions.json` rubric for final live action scores; raw v1 exact-name-label scores are retained for audit. The separate semantic stress fixture tests mechanisms rather than broad production accuracy.
