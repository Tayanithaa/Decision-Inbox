from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from gateway.database import connect, initialize
from schemas.models import EmailMessage
from schemas.models import (
    DecisionCard,
    FeedItem,
    FeedResponse,
    HealthResponse,
    PriorityScore,
    SyncResponse,
)
from tools.guardian import inspect_untrusted_text
from tools.priority_score import priority_score

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEMO_DATA_PATH = PROJECT_ROOT / "eval" / "demo_emails.json"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "decision_inbox.sqlite3"


def create_app(
    database_path: str | Path | None = None,
    demo_data_path: str | Path | None = None,
) -> FastAPI:
    db_path = database_path or os.getenv("DECISION_INBOX_DB_PATH", str(DEFAULT_DB_PATH))
    seed_path = Path(demo_data_path or DEMO_DATA_PATH)
    connection = connect(db_path)
    initialize(connection)
    app = FastAPI(
        title="Decision Inbox",
        description="Local-first decision feed demo. No live mailbox or write actions.",
        version="0.1.0",
    )
    app.state.database = connection
    app.mount("/ui", StaticFiles(directory=PROJECT_ROOT / "ui"), name="ui")

    @app.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(PROJECT_ROOT / "ui" / "index.html")

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        try:
            connection.execute("SELECT 1").fetchone()
        except sqlite3.Error as error:
            raise HTTPException(status_code=503, detail="Database is unavailable") from error
        return HealthResponse(status="ok", database="ok")

    @app.post("/sync", response_model=SyncResponse)
    def sync_demo_inbox() -> SyncResponse:
        try:
            raw_emails = json.loads(seed_path.read_text(encoding="utf-8"))
            emails = [EmailMessage.model_validate(row) for row in raw_emails]
        except (OSError, json.JSONDecodeError, ValueError) as error:
            raise HTTPException(status_code=500, detail="Could not load valid demo email data") from error

        now = datetime.now(timezone.utc).isoformat()
        ranked: list[tuple[EmailMessage, PriorityScore, str]] = []
        blocked_count = 0
        for email in emails:
            verdict = inspect_untrusted_text(f"{email.subject}\n{email.body_text}")
            if verdict.verdict == "blocked":
                blocked_count += 1
            ranked.append((email, priority_score(email), verdict.verdict))

        ranked.sort(key=lambda item: (-item[1].score, item[0].received_at, item[0].id))
        eligible = [item for item in ranked if item[2] != "blocked"]
        try:
            with connection:
                connection.execute("DELETE FROM rankings")
                connection.execute("DELETE FROM messages")
                for email, _, verdict in ranked:
                    connection.execute(
                        """
                        INSERT INTO messages
                            (id, thread_id, sender, recipients, subject, body_text,
                             received_at, guardian_verdict)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            email.id,
                            email.thread_id,
                            email.sender,
                            json.dumps(email.recipients),
                            email.subject,
                            email.body_text,
                            email.received_at.isoformat(),
                            verdict,
                        ),
                    )
                for rank, (email, score_result, _) in enumerate(eligible, start=1):
                    connection.execute(
                        """
                        INSERT INTO rankings
                            (message_id, score, features_json, reason, rank, computed_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            email.id,
                            score_result.score,
                            score_result.features.model_dump_json(),
                            score_result.reason,
                            rank,
                            now,
                        ),
                    )
        except sqlite3.Error as error:
            raise HTTPException(status_code=500, detail="Could not persist inbox ranking") from error
        return SyncResponse(
            source="demo",
            imported=len(emails),
            ranked=len(eligible),
            blocked=blocked_count,
        )

    @app.get("/feed", response_model=FeedResponse)
    def get_feed(
        cursor: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int | None, Query(ge=1, le=10)] = None,
    ) -> FeedResponse:
        page_size = 5 if cursor == 0 else 10
        if limit is not None and limit != page_size:
            raise HTTPException(
                status_code=422,
                detail=f"Page size must be {page_size} for cursor {cursor}",
            )
        rows = connection.execute(
            """
            SELECT r.rank, m.id, m.subject, m.guardian_verdict, r.reason, r.score
            FROM rankings AS r
            JOIN messages AS m ON m.id = r.message_id
            WHERE m.guardian_verdict != 'blocked' AND r.rank > ?
            ORDER BY r.rank
            LIMIT ?
            """,
            (cursor, page_size + 1),
        ).fetchall()
        has_more = len(rows) > page_size
        page_rows = rows[:page_size]
        items = [
            FeedItem(
                rank=row["rank"],
                message_id=row["id"],
                title=row["subject"],
                reason=row["reason"],
                score=row["score"],
                card_status="ready",
                guardian_verdict=row["guardian_verdict"],
            )
            for row in page_rows
        ]
        next_cursor = page_rows[-1]["rank"] if has_more and page_rows else None
        return FeedResponse(items=items, next_cursor=next_cursor)

    @app.get("/cards/{message_id}", response_model=DecisionCard)
    def get_card(message_id: str) -> DecisionCard:
        row = connection.execute(
            """
            SELECT id, subject, body_text, guardian_verdict
            FROM messages WHERE id = ?
            """,
            (message_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Message not found")
        if row["guardian_verdict"] == "blocked":
            raise HTTPException(status_code=404, detail="Blocked message is excluded from agent context")
        return DecisionCard(
            message_id=row["id"],
            title=row["subject"],
            status="ready",
            summary=row["body_text"],
            citations=[{"source_id": row["id"], "quote": row["body_text"]}],
        )

    return app


app = create_app()
