# Decision Inbox

Decision Inbox turns a busy inbox into a ranked feed of decisions. This repository starts with a runnable, local-first thin slice: synthetic demo email, deterministic triage, a persisted SQLite ranking, cursor pagination, a minimal web UI, and a strict rule that email is untrusted data.

## Run locally

Requires Python 3.11 or newer.

```powershell
cd C:\Projects\Decision-Inbox\Decision-Inbox
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn gateway.app:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), then choose **Load demo inbox**. The first page contains five ranked emails; **Next 10** reads the next stored ranks without rescoring.

The demo uses synthetic data only. It does not connect to Gmail, send email, create drafts, access a calendar, or execute actions. The API has no send/delete/action execution endpoints.

## Run tests

```powershell
python -m pytest
```

## API

- `POST /sync` loads and ranks the bundled synthetic inbox.
- `GET /feed?cursor=0` returns the first five ranked items.
- `GET /feed?cursor=5` returns the next ten.
- `GET /cards/{message_id}` returns the source email as cited evidence.
- `GET /health` reports service and database health.

The feed reads rankings persisted during sync. A feed request never calls a model or recomputes scores.

## Repository map

The folders reflect the target architecture in the project specification. The gateway, ranking utility, schemas, demo dataset, UI, and focused tests form the current thin slice. Agents, orchestrator, MCP servers, RAG, approval policy, and evaluation harness are scaffolds for later phases; their presence does not imply live integrations.

See [AGENTS.md](AGENTS.md) for safety and contribution rules and [eval/README.md](eval/README.md) for evaluation plans.
