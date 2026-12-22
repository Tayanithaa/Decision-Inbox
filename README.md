# Decision Inbox

Decision Inbox turns a busy inbox into a ranked feed of decisions. It connects to a real Google account through user-consented OAuth, syncs Gmail incrementally, reads Calendar events, ranks messages locally, and stores the feed and action history in SQLite. An on-demand in-process agent workflow uses local Ollama for triage and decision recommendations, with same-thread context and source citations. Email remains untrusted data.

## Run locally

Requires Python 3.11 or newer.

```powershell
cd C:\Projects\Decision-Inbox\Decision-Inbox
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Fill GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env
uvicorn gateway.app:app --reload --env-file .env
```

Open [http://localhost:8000](http://localhost:8000), connect the Google account, and choose **Sync Gmail**. The first page contains five ranked messages; **Show next 10** reads the next stored ranks without rescoring. Use the date picker above the Priority Queue and choose **Show mail** to filter to a local calendar date; clicking an email's received date applies that date as a shortcut. Choose **Clear date** to return to all mail. Choose **Open full email** to read the message and headers. **New email draft** and **Plan event** are available from the main controls; replies can also be drafted from an email. The action queue shows the exact payload before approval.

From an email's full view, choose **Run agent workflow** to run Guardian,
Triage, Context, Decision, and Action recommendation stages. This is on-demand
and analyzes one message plus up to five earlier, non-blocked messages in its
Gmail thread. It does not update the persisted inbox ranking or create any
actions. The feed ranking remains deterministic and fast during Gmail sync.

## Google OAuth setup

1. In Google Cloud Console, create a project and enable the Gmail API and Google Calendar API.
2. Configure the OAuth consent screen. While the app is in testing, add the Google account you intend to use as a test user.
3. Create an OAuth client ID for a **Web application** and register this exact authorized redirect URI: `http://localhost:8000/auth/google/callback`.
4. Put the client ID and secret in the local `.env` file. Do not send credentials in chat or commit them.
5. Start the server and click **Connect Google**. Google requests Gmail read, Gmail draft creation, Calendar read, and Calendar event creation permissions. The OAuth token is stored locally under `data/`, which is git-ignored. If an existing token lacks the new write permissions, reconnect and grant them.

The initial Gmail sync reads the configured `GMAIL_SYNC_QUERY` (defaults to `in:inbox`) and stores its history ID. Later syncs use Gmail history to fetch changed messages. Previously stored non-Gmail/legacy rows are not included in the live feed. Calendar reads default to the coming 30 days.

New email drafts, reply drafts, and calendar events are only created from an explicitly approved queue item. Gmail drafts are never sent. Calendar events use `sendUpdates=none`, so event creation does not send attendee invitations. Sending and deleting email are not supported. Each proposed, approved, rejected, and executed action is recorded in the local audit log.

## Ollama setup

Install and start Ollama locally, then pull the configured model:

```powershell
ollama pull llama3.2
```

The defaults in `.env.example` use `http://localhost:11434` and `llama3.2`. Change `OLLAMA_BASE_URL` or `OLLAMA_MODEL` in your local `.env` if needed. Email content is sent only to that configured Ollama endpoint for brief generation; the default is local. If Ollama is unavailable, the source email remains accessible and the brief endpoint returns an actionable error.

## Run tests

```powershell
python -m pytest
```

## API

- `GET /auth/status` reports whether OAuth is configured and connected.
- `GET /auth/google/start` starts the Google OAuth consent flow.
- `GET /auth/google/callback` completes OAuth and stores the token locally.
- `POST /sync` incrementally syncs the connected Gmail inbox and ranks messages.
- `GET /feed?cursor=0` returns the first five ranked items.
- `GET /feed?cursor=5` returns the next ten.
- `GET /feed?received_on=2026-12-22&timezone_offset_minutes=-330` filters mail to a local calendar date; the offset is minutes from the browser's local timezone.
- `GET /cards/{message_id}` returns the source email as cited evidence.
- `GET /cards/{message_id}/brief` returns a local Ollama brief with exact, source-verified quotes.
- `POST /cards/{message_id}/workflow` runs the on-demand Guardian → Triage → Context → Decision → Action recommendation pipeline.
- `GET /calendar/events` reads upcoming events from the primary calendar.
- `GET /actions?status=proposed` lists actions awaiting approval.
- `POST /actions` proposes an `email_draft`, `draft_reply`, or `calendar_event`.
- `POST /actions/{id}/approve` records approval; `POST /actions/{id}/execute` performs the approved write.
- `POST /actions/{id}/reject` rejects a proposal.
- `GET /audit` returns the local action audit history.
- `GET /health` reports service and database health.

The feed reads rankings persisted during sync. A feed request never calls a model or recomputes scores. Ollama is called only when a brief is explicitly requested.

## Repository map

The folders reflect the target architecture in the project specification. The gateway, Google OAuth integration, deterministic ranking, local Ollama, in-process agent workflow, approval-gated actions, schemas, UI, and focused tests are implemented. Distributed A2A orchestration, MCP servers, semantic RAG, and the evaluation harness remain future work; their presence does not imply live integrations.

See [AGENTS.md](AGENTS.md) for safety and contribution rules and [eval/README.md](eval/README.md) for evaluation plans.
