# Orchestrator

`workflow.py` implements the local, on-demand sequence invoked by
`POST /cards/{message_id}/workflow`:

1. Guardian screens the message before model use.
2. Triage uses local Ollama to return priority, response need, action items,
   dates, and source citations.
3. Context retrieves up to five earlier, non-blocked messages from the same
   Gmail thread.
4. Decision combines triage and thread context into a cited recommendation.
5. Action returns a recommendation only; it cannot execute or approve writes.

The existing A2A Agent Card discovery, load-based routing, per-skill timeouts,
and separately hosted agent services are still planned and are not implemented.
