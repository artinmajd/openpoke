# Architecture and code review guide

OpenPoke separates talking with the user from doing background work. The Interaction Agent coordinates tasks. Execution agents, also called workers, carry out instructions using tools and retain task history under a name. These are application roles with prompts, tools, and saved state; they are not separately trained models.

## Original flow and overload

In the baseline, [`_render_active_agents`](../server/agents/interaction_agent/agent.py) loads every worker name from the JSON roster and renders all names into `<active_agents>`. Both user turns and worker-result turns pass through prompt preparation. Every saved worker therefore contributes text even when it is unrelated to the current request.

The problem is growing coordinator context and choosing among many names. It is not that every saved worker executes on every turn. Worker reuse matters: an older worker may own the email thread or context needed for a follow-up.

## Current request flow

```mermaid
flowchart TD
    U[User message] --> IA[Interaction Agent runtime]
    IA --> P[Prepare conversation context]
    R[JSON worker roster] --> C[Sync local metadata cache]
    L[First saved worker instructions] --> C
    C --> S[Keyword and local vector ranking]
    P --> S
    S --> K[Bounded shortlist with recent context]
    K --> M[Interaction Agent model call]
    M --> Q[Search other workers if needed]
    Q --> C
    Q --> M
    M --> D[Dispatch to an existing or new worker]
    D --> W[Execution Agent and its tool loop]
    W --> B[Batch results within the work chain]
    B --> IA
    M --> O[Reply or draft for the user]
```

The search edge represents a later tool round, not an automatic loop. The model can also answer directly. Inbox notifications and scheduled jobs are additional entry points. Worker callbacks inherit the initiating work chain; independent background events start their own chain.

## How selection works

1. Synchronize names against the original JSON roster. New names get a short purpose from their first saved request; names removed from the roster are removed from the cache.
2. Use the current query. For a short or referential request such as “send it,” add a bounded tail of recent conversation to the search text.
3. Rank name/purpose text with BM25-style keyword matching and normalized local MiniLM embeddings. Cosine similarity here is a dot product between normalized vectors.
4. Combine the ranked lists with reciprocal-rank fusion: a worker contributes `1 / (60 + rank)` from each ranking where its score is positive. This combines ranks rather than incompatible raw score scales.
5. Prioritize explicit full-name matches and recognizable callback sources. For the normal hybrid shortlist, reserve up to two recent dispatches. Fill remaining places by the combined ranking, up to eight workers by default.
6. Render escaped names and descriptions within a 5,000-character section budget. Pathological long names can reduce the number actually rendered.

The Interaction Agent still makes the final routing decision. A retrieval score is a relevance signal, not proof that a worker owns a task. `search_workers` searches the whole catalog and returns another bounded candidate list; it does not dispatch a worker. Explicit fallback searches do not reserve places for unrelated recent workers.

## Storage and fallback behavior

The JSON roster stays the source of worker identity. Existing execution logs remain the source of task history. SQLite is a local metadata/vector cache, not a replacement for either. Worker vectors are stored with a content/model fingerprint; query vectors have a bounded memory cache.

The pinned MiniLM model is downloaded explicitly during setup and runs locally on CPU. Chat turns load local model files only. The routing model still uses OpenRouter and therefore incurs normal model usage costs. If local embeddings fail, keyword/context ranking remains available; a fixed cooldown allows later recovery without repeatedly attempting a broken model on every turn.

This uses a database file for persistence but does not require a vector database service or an approximate-nearest-neighbor index. At the tested sizes, exact local scoring is simple to run and inspect. For much larger catalogs, an index could be added behind the same selection interface.

## Shared work limits

The original eight-iteration limit is per Interaction Agent run. A worker result starts another run, so that limit alone cannot bound a callback chain. The new shared chain allows 24 model-call attempts, 12 dispatches, and 64 Interaction Agent tool calls by default. Failed model attempts count. A callback inherits the same counters; a new user message gets fresh counters.

Within one run, the first normalized worker search executes, the second identical search reuses its result and warns, and the third stops the chain. A stop produces one useful user notice and warns that earlier actions may have completed. These are operation limits, not a dollar cap. See [SAFEGUARDS.md](../evaluation/SAFEGUARDS.md).

## Files to open during review

| File | Responsibility |
|---|---|
| [interaction_agent/agent.py](../server/agents/interaction_agent/agent.py) | The exact integration point: render a shortlist instead of all names. |
| [execution/retrieval.py](../server/services/execution/retrieval.py) | Metadata persistence, embeddings, keyword ranking, fusion, recency, bounded rendering, and recovery. |
| [interaction_agent/tools.py](../server/agents/interaction_agent/tools.py) | Add `search_workers`; record dispatch metadata before normal worker execution. |
| [interaction_agent/system_prompt.md](../server/agents/interaction_agent/system_prompt.md) | Tell the coordinator that candidates are a shortlist and to search when an owner may be missing. |
| [work_chain.py](../server/work_chain.py) | Shared counters, stop reasons, and once-per-chain notices. |
| [interaction_agent/runtime.py](../server/agents/interaction_agent/runtime.py) | Start/inherit chains, detect repeated searches, and report helpful failures. |
| [execution_agent/batch_manager.py](../server/agents/execution_agent/batch_manager.py) | Preserve chain context and keep separate requests' results in separate batches. |
| [openrouter_client/client.py](../server/openrouter_client/client.py) | Reserve shared model budget before HTTP and check again after a response. |
| [execution_agent/runtime.py](../server/agents/execution_agent/runtime.py) | Check for a stopped chain before executing returned tools. |
| [routes/chat.py](../server/routes/chat.py) | Clear retrieval data when chat history is cleared. |
| [config.py](../server/config.py) | Shortlist, recent-slot, model, and work-budget settings. |
| [prepare_embeddings.py](../server/services/execution/prepare_embeddings.py) | Explicit one-time public-model setup. |
| [tests](../tests) | Deterministic regression checks with network prohibited. |
| [evaluation/run.py](../evaluation/run.py) and [score.py](../evaluation/score.py) | Shared fixtures, actual-runtime probes, measurements, and action scoring. |

## Compare revisions

```sh
git diff openpoke-original openpoke-baseline-v1 -- server/
git diff openpoke-baseline-v1 HEAD -- server/
```

The first diff isolates model/Composio compatibility setup. The second shows the overload fix and safeguards. The original, runnable baseline, and development checkout have separate ignored runtime data. [COMPARISON.md](../COMPARISON.md) explains how to run each.
