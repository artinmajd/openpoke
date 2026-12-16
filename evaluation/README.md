# Evaluate worker discovery

Read the [current results](REPORT.md), then inspect the [reference cases](cases/submission-v1.json) and [raw evidence index](results/README.md).

## One evaluator for both versions

`run.py --repo PATH` imports that checkout's real application code. Keep this evaluator in the submission checkout and point it at the baseline; do not create divergent copies of the tests. The pinned original and runnable baseline remain unchanged.

The latest fixture has 12 cases with expected relevance and routing actions frozen before paid execution. Its 16 reference workers are expanded with deterministic synthetic distractors. Labels are never included as instructions in model input. Baseline prompt construction exposes names only; hybrid adds short purposes as its real implementation does.

The earlier `routing.json` and `semantic-stress.json` fixtures support development history and ablations. Their holdout labels should not be treated as fresh once used during development. See [PILOT.md](PILOT.md) for that history.

## Run without API charges

After the root README's setup:

```sh
.venv/bin/python tests/run_offline.py
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo . --fixture evaluation/cases/submission-v1.json --sizes 50 200 1000 --output /tmp/hybrid-retrieval.json
.venv/bin/python evaluation/run.py --repo ../openpoke-baseline --fixture evaluation/cases/submission-v1.json --sizes 1000 --output /tmp/baseline-retrieval.json
```

The first command blocks network connections and uses fake responses. The other commands measure local prompt preparation; the semantic run uses the real public embedding model downloaded during setup. A fake embedding is never presented as evidence of semantic quality.

## Score saved paid decisions without calling a model

```sh
.venv/bin/python evaluation/score.py --input evaluation/results/submission-baseline-live.json --fixture evaluation/cases/submission-v1.json --output /tmp/baseline-score.json
.venv/bin/python evaluation/score.py --input evaluation/results/submission-hybrid-live.json --fixture evaluation/cases/submission-v1.json --output /tmp/hybrid-score.json
```

The scorer rejects a mismatched fixture hash and scores every saved repeat. The new fixture embeds action exceptions; `routing-actions.json` preserves older pilot overrides for compatibility.

## Optional new paid runs

Add `--live --repeats 2 --max-cost-usd 4` to a `run.py` command to call the configured OpenRouter model. The evaluator uses the selected checkout's actual Interaction Agent runtime, with model output bounded to 700 tokens at temperature zero. It records worker names, replies, local fallback searches, requests, usage, cost, and errors. Worker execution, Gmail actions, reminders, and real conversation writes are intercepted. Independent deterministic tests verify the interception and current repeated-search guard.

The dollar threshold stops on observed provider spend and is soft; an in-flight request can exceed it. It is a test-harness limit, separate from the app's per-chain operation counts. Provider costs stay null when not returned, rather than being guessed.

## Interpret metrics carefully

Retrieval recall measures whether expected workers are visible; action correctness measures the model's actual selection. A full roster has perfect retrieval recall by construction. Neither retrieval coverage nor a correct name proves task completion. Candidate-section token proxies are reproducible text-size measures; provider input-token counts are the billed usage measurements. Local preparation time and model-loop duration are separate metrics.

No real inbox text, credentials, or production worker state belongs in fixtures or results. Catalogs and histories used by evaluation are synthetic and temporary. Saved files include commits and source/fixture/evaluator hashes so the evidence remains tied to the code that produced it.
