# Triage agent

Purpose: score messages and persist a stable ranked list. The current thin slice uses the deterministic scorer in `tools/priority_score.py`; model-assisted second-stage ranking is not implemented.

Inputs and outputs must use Pydantic schemas. Never rescore on a feed page request.
