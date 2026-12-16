# Agent loop safeguards — offline validation

The development branch adds deterministic control-flow safeguards. The runnable baseline and original worktrees are unchanged. The earlier pilot in [PILOT.md](PILOT.md) predates these additions. A separate frozen-case comparison now exercises the current Interaction Agent loop with real model calls and simulated worker actions; see `results/submission-comparison.json`. Budget exhaustion, callback cycles, and repeated-search stopping are validated deterministically offline.

## Behavior

- Each new user request starts a fresh work chain. An independent inbox notification or scheduled worker execution starts its own chain. Worker-result callbacks inherit the original chain through Python ContextVars and asyncio task creation; background threads inherit it through `asyncio.to_thread`.
- Each chain allows 24 total model-call attempts (Interaction Agent, execution agents and nested LLM tasks using the shared client), 12 worker dispatches, and 64 Interaction Agent tool calls. Failed model attempts count. Reservations are thread-safe and made before the operation. The original eight-iteration limit per Interaction Agent run remains.
- Model calls are checked again after awaiting a response, and execution agents check before executing returned tools. A stop prevents further automated work; an already-in-flight external action cannot be rolled back.
- Worker batches are partitioned by chain, so simultaneous independent requests cannot merge their results or inherit each other's budget. Parallel workers in the same chain still aggregate results.
- Within one Interaction Agent run, a worker-search query is normalized by case and whitespace (and capped to the tool's 1,000-character input). The first request executes; the second reuses its result and warns the model; the third stops the chain. Different queries remain allowed. This is an execution guard, separate from the embedding cache.
- Limits, repeated searches, and unexpected Interaction Agent failures produce a helpful, sanitized chat reply. At most one stop notice is written per chain even if multiple callbacks arrive. Worker completion evidence is still logged. The notice explicitly warns that prior actions may have completed. Raw exceptions stay in internal logs.

Configuration in `.env` (restart backend after changes):

```dotenv
OPENPOKE_CHAIN_MODEL_CALLS=24
OPENPOKE_CHAIN_DISPATCHES=12
OPENPOKE_CHAIN_TOOL_CALLS=64
```

These are per-chain operation counts, not a monetary cap or a wall-clock deadline. They live in memory in this single-process prototype. A new request gets a fresh budget, so these safeguards do not limit account-wide spend. Search-repeat caching is deliberately run-scoped: later callbacks may see changed worker data and search again, but remain bounded by the shared chain budget. Description freshness remains an unresolved separate limitation.

## Offline tests

```sh
.venv/bin/python tests/run_offline.py
```

The runner substitutes dummy credential environment variables, disables Hugging Face network lookup, and blocks socket `connect` and `connect_ex` before test discovery. It fails if any connection is attempted, including attempts swallowed by application exception handlers. All model completions, worker executions and conversation writes are mocked. The shared HTTP client is exercised using a fake transport; there is no real OpenRouter traffic. The full output is saved to `results/safeguards-offline.txt`.

Tests cover:

- Helpful iteration-limit and internal-error replies; sanitized details; one stop notice and retrying a failed log write.
- Identical queries with different case/whitespace; one actual local search; warning on reuse; stop on the third; distinct queries allowed.
- Atomic model budgets under parallel access; failures charged as attempts; in-flight model responses discarded after a parallel stop.
- Model limits shared across multiple callbacks and a simulated worker request through the real client code.
- Dispatch rejection before roster mutation; a reserved dispatch not double-counted; callback cycles terminate at the chain budget.
- Real asyncio callback tasks inherit the same budget, independent background events start fresh budgets, and new user messages recover from a stopped chain.
- Overlapping chains have separate batches; parallel workers within one chain still batch correctly.
- Worker tools are not executed if the chain stops while a model response is pending.
- Earlier retrieval, prompt-construction, routing-integration, and evaluator-scoring regression tests.

The 46-test suite validates stopping behavior and accounting with zero network attempts. The new paid routing comparison covers normal routing through the guarded runtime; it does not deliberately force every safeguard or validate the quality of real-model responses to stop warnings. Cost and action-score changes cannot be attributed to safeguards alone.
