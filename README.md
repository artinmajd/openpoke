# OpenPoke take-home: bounded worker discovery

The original Interaction Agent receives every saved worker name on each turn. This branch replaces that full roster with a small, relevant shortlist while preserving access to older workers.

The solution combines **keyword search, local MiniLM embeddings, and recent dispatch context**. It exposes up to eight workers within a 5,000-character roster budget. A fallback search can discover workers outside the first shortlist. Shared request/callback budgets and repeated-search detection bound runaway work and provide helpful errors.

## Review and test without API keys

Tested with **Python 3.12 and Node 22**. From this branch's checkout:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r server/requirements-retrieval-lock.txt
.venv/bin/python tests/run_offline.py
```

The tests block network connections, substitute dummy credentials, and use simulated model responses and worker actions. No OpenRouter account or Gmail connection is needed. Results are saved under `evaluation/results/`.

To evaluate actual local semantic retrieval, download the pinned public model once, then run the saved cases:

```sh
.venv/bin/python -m server.services.execution.prepare_embeddings
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo . --fixture evaluation/cases/submission-v1.json --output /tmp/openpoke-retrieval.json
```

This runs embeddings locally and does not call OpenRouter. The download transfers public model files only.

For the same comparison against the unchanged runnable baseline:

```sh
git worktree add --detach ../openpoke-baseline openpoke-baseline-v1
HF_HUB_OFFLINE=1 .venv/bin/python evaluation/run.py --repo ../openpoke-baseline --fixture evaluation/cases/submission-v1.json --output /tmp/openpoke-baseline.json
```

Live evaluation is optional and costs money. `--live` exercises the selected worktree's actual Interaction Agent loop while stubbing worker execution, email operations, and conversation writes. Expected actions are saved in the fixture before running; do not infer them from baseline output. `--max-cost-usd` stops after observed provider spend reaches a soft limit; an in-flight request may exceed it.

## What to inspect

- `server/agents/interaction_agent/agent.py`: the entry point replacing full-roster rendering.
- `server/services/execution/retrieval.py`: keyword/vector fusion, recent context, local cache, and fallback behavior.
- `server/work_chain.py`: shared model/dispatch/tool budgets and once-per-chain stop notices.
- `tests/`: deterministic regression tests; `evaluation/cases/`: saved reference cases.
- `evaluation/results/`: raw measurements. The earlier pilot and its limitations are described in `evaluation/REPORT.md`; safeguards are described in `evaluation/SAFEGUARDS.md`.

`openpoke-original` preserves the exact upstream commit. `openpoke-baseline-v1` adds only setup compatibility changes and reproducibility files; see `COMPARISON.md`. The first-instruction worker descriptions can become stale, and current evaluations are synthetic. We do not claim production accuracy or statistically proven latency improvements.

---

# OpenPoke 🌴

OpenPoke is a simplified, open-source take on [Interaction Company’s](https://interaction.co/about) [Poke](https://poke.com/) assistant—built to show how a multi-agent orchestration stack can feel genuinely useful. It keeps the handful of things Poke is great at (email triage, reminders, and persistent agents) while staying easy to spin up locally.

- Multi-agent FastAPI backend that mirrors Poke's interaction/execution split, powered by [OpenRouter](https://openrouter.ai/).
- Gmail tooling via [Composio](https://composio.dev/) for drafting/replying/forwarding without leaving chat.
- Trigger scheduler and background watchers for reminders and "important email" alerts.
- Next.js web UI that proxies everything through the shared `.env`, so plugging in API keys is the only setup.

## Requirements
- Python 3.10+
- Node.js 18+
- npm 9+

## Quickstart
1. **Clone and enter the repo.**
   ```bash
   git clone https://github.com/shlokkhemani/OpenPoke
   cd OpenPoke
   ```
2. **Create a shared env file.** Copy the template and open it in your editor:
   ```bash
   cp .env.example .env
   ```
3. **Get your API keys and add them to `.env`:**
   
   **OpenRouter (Required)**
   - Create an account at [openrouter.ai](https://openrouter.ai/)
   - Generate an API key
   - Replace `your_openrouter_api_key_here` with your actual key in `.env`
   
   **Composio (Required for Gmail)**
   - Sign in at [composio.dev](https://composio.dev/)
   - Create an API key
   - Set up Gmail integration and get your auth config ID
   - Replace `your_composio_api_key_here` and `your_gmail_auth_config_id_here` in `.env`
4. **(Required) Create and activate a Python 3.10+ virtualenv:**
   ```bash
   # Ensure you're using Python 3.10+
   python3.10 -m venv .venv
   source .venv/bin/activate
   
   # Verify Python version (should show 3.10+)
   python --version
   ```
   On Windows (PowerShell):
   ```powershell
   # Use Python 3.10+ (adjust path as needed)
   python3.10 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   
   # Verify Python version
   python --version
   ```

5. **Install backend dependencies:**
   ```bash
   pip install -r server/requirements.txt
   ```
6. **Install frontend dependencies:**
   ```bash
   npm install --prefix web
   ```
7. **Start the FastAPI server:**
   ```bash
   python -m server.server --reload
   ```
8. **Start the Next.js app (new terminal):**
   ```bash
   npm run dev --prefix web
   ```
9. **Connect Gmail for email workflows.** With both services running, open [http://localhost:3000](http://localhost:3000), head to *Settings → Gmail*, and complete the Composio OAuth flow. This step is required for email drafting, replies, and the important-email monitor.

The web app proxies API calls to the Python server using the values in `.env`, so keeping both processes running is required for end-to-end flows.

## Project Layout
- `server/` – FastAPI application and agents
- `web/` – Next.js app
- `server/data/` – runtime data (ignored by git)

## License
MIT — see [LICENSE](LICENSE).

## Hybrid worker discovery (take-home implementation)

The development branch replaces the full worker roster in Interaction Agent prompts with a bounded hybrid shortlist. The original and runnable baseline are preserved in separate Git worktrees; see [COMPARISON.md](COMPARISON.md).

Install the local embedding runtime and download the pinned model once:

```sh
pip install -r server/requirements-retrieval.txt
python -m server.services.execution.prepare_embeddings
```

`server/requirements-retrieval-lock.txt` records the exact tested development dependencies. The baseline dependency snapshot remains unchanged. Model files, worker metadata, and cached vectors live under ignored `server/data/`. No embedding API key or vector database service is required. Existing worker logs supply short purpose descriptions on first migration; migration can add cold-start time for a large old roster.

By default, each turn exposes up to eight workers, including up to two recently dispatched workers, with a 5,000-character roster-section budget. `OPENPOKE_WORKER_SHORTLIST_SIZE` (1–20) and `OPENPOKE_WORKER_RECENT_SLOTS` control those limits. The Interaction Agent can use `search_workers` to discover workers beyond its initial shortlist. Clearing chat history also clears the retrieval metadata and vectors. If the local model is not installed, keyword/context search stays available and the prompt marks semantic retrieval as unavailable.

Saved test cases, per-case metrics, paid-model routing results, limitations, and reproduction commands are in [evaluation/REPORT.md](evaluation/REPORT.md). Both worktrees are evaluated by the same suite; no evaluation files need to be copied into the pinned baseline.

## Agent loop safeguards

The development version bounds a request and its worker callbacks with shared model-call, dispatch, and coordinator-tool budgets. Repeated identical worker searches within a run reuse the first result once, then stop on the third attempt. Stops produce one helpful chat notice per chain. See [evaluation/SAFEGUARDS.md](evaluation/SAFEGUARDS.md) for defaults, remaining limitations, and tests.

Run all regression tests with network connections prohibited:

```sh
.venv/bin/python tests/run_offline.py
```
