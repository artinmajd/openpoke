# Comparison environments

Original upstream commit: `5b5f635935a64ab37884c025d70abb0ed731c094`.

## Git references and folders

- `openpoke-original`: detached at tag `openpoke-original`. Exact upstream code; no setup patches or credentials copied here.
- `openpoke-baseline`: branch `codex/runnable-baseline`, initially pinned by tag `openpoke-baseline-v1`. Use that tag to recover the reference if the branch changes.
- `openpoke`: branch `codex/agent-retrieval`, starts at the same baseline commit. Contains the overload fix; the ready version is also published on the fork’s `main` branch.

Baseline code changes: use `anthropic/claude-sonnet-4.6` for all five model roles and use `connected_accounts.link` instead of the retired `initiate` flow. Agent routing and roster behavior are unchanged. The dependency snapshot and this guide are reproducibility additions.

## Run the baseline

From the `openpoke-baseline` folder, use separate terminals:

```sh
.venv/bin/python -m server.server --host 127.0.0.1 --port 8002
```

```sh
npm run dev --prefix web -- --hostname 127.0.0.1 --port 3001
```

Open http://127.0.0.1:3001. Its ignored `.env` has `PY_SERVER_URL=http://127.0.0.1:8002`. The development folder uses frontend port 3000 and backend port 8001. Distinct frontend origins keep browser storage separate. Authorize or refresh Gmail status from each app as needed; the baseline starts without copied conversation logs, worker logs, reminders, or Gmail watcher state.

Only run one Gmail-connected backend at a time during live tests: each starts an inbox watcher and reminder scheduler. Separate ports do not prevent duplicate external actions. Switching versions does not disconnect or revoke the shared Composio account.

## Reproducible dependencies and comparisons

Python 3.12.8 and Node 22.18.0 were used. `server/requirements-baseline.txt` captures the installed Python packages; `web/package-lock.json` pins frontend packages. For a fresh environment, create `.venv`, install the baseline requirements, and run `npm ci --prefix web`.

Keep credentials in ignored `.env` files. Do not copy secrets into tracked files or evaluation fixtures. Each worktree has its own ignored `server/data` directory; do not symlink or share it.

Run the same evaluation cases, roster fixtures, model configuration, and dependency versions against both versions. Save results with the Git commit, model ID, fixture identity, and run settings. For real-model comparisons, repeat cases to account for variability. For deterministic tests, mock model and Gmail responses. The shared suite and saved measurements are in the development checkout under `evaluation/`; see [the current evaluation](evaluation/REPORT.md) and [the evidence index](evaluation/results/README.md). Run its evaluator with `--repo ../openpoke-baseline` to load baseline code without changing the baseline worktree.

Useful comparisons:

```sh
git diff openpoke-original openpoke-baseline-v1 -- server/
git diff openpoke-baseline-v1 codex/agent-retrieval --
git worktree list
```

## Initial verification

Verified before pinning: backend health, frontend response, one minimal OpenRouter tool-call response, an active Composio Gmail connection, and the app's Gmail status/profile path. Email search, sending, reminders, and full conversational workflows have not been validated end to end. This is a runnable baseline, not a claim that upstream has no defects.
