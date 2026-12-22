from __future__ import annotations

import sqlite3

from integrations.ollama import extract_evidence_candidates
from schemas.models import Citation, EmailMessage


class ContextAgent:
    def retrieve_thread_context(
        self,
        connection: sqlite3.Connection,
        email: EmailMessage,
        limit: int = 5,
    ) -> list[Citation]:
        rows = connection.execute(
            """
            SELECT id, subject, body_text
            FROM messages
            WHERE thread_id = ? AND id != ? AND source = 'gmail'
              AND guardian_verdict != 'blocked'
            ORDER BY received_at DESC, id
            LIMIT ?
            """,
            (email.thread_id, email.id, limit),
        ).fetchall()
        citations: list[Citation] = []
        for row in rows:
            passages = extract_evidence_candidates(
                row["subject"], row["body_text"]
            )
            citations.extend(
                Citation(source_id=row["id"], quote=passage)
                for passage in passages[:3]
            )
        return citations
