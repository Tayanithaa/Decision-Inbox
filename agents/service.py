from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException


def create_agent_app(card_path: Path) -> FastAPI:
    card = json.loads(card_path.read_text(encoding="utf-8"))
    app = FastAPI(title=card["name"], description=card["description"])

    @app.get("/health")
    def health() -> dict[str, object]:
        return {
            "status": "scaffold",
            "queue_depth": 0,
            "capacity": 1,
            "avg_latency_ms": 0,
        }

    @app.get("/.well-known/agent-card.json")
    def agent_card() -> dict[str, object]:
        return card

    @app.post("/tasks")
    def submit_task() -> None:
        raise HTTPException(status_code=501, detail="A2A task processing is not implemented")

    return app
