from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from email.utils import parseaddr
from datetime import date as Date
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Protocol
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from oauthlib.oauth2 import OAuth2Error
from requests.exceptions import RequestException

from gateway.database import connect, initialize
from schemas.models import (
    AuthStatus,
    ActionListResponse,
    ActionProposal,
    ActionRecord,
    AgentWorkflowResponse,
    CalendarEventsResponse,
    DecisionCard,
    EmailMessage,
    FeedItem,
    FeedResponse,
    HealthResponse,
    MailBrief,
    PriorityScore,
    SyncResponse,
    DraftReplyProposal,
    EmailDraftProposal,
)
from integrations.google_workspace import (
    REQUESTED_SCOPES,
    CalendarEvent,
    GmailInboxChanges,
    GoogleIntegrationError,
    GoogleNotConnectedError,
    GoogleWorkspace,
)
from integrations.ollama import OllamaClient, OllamaIntegrationError
from orchestrator.workflow import DecisionInboxWorkflow
from tools.guardian import inspect_untrusted_text
from tools.priority_score import priority_score

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "decision_inbox.sqlite3"
_EMAIL_ADDRESS_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
logger = logging.getLogger(__name__)


def _is_email_address(value: str) -> bool:
    return bool(_EMAIL_ADDRESS_PATTERN.fullmatch(value))


def _action_record(row: sqlite3.Row | None) -> ActionRecord:
    if row is None:
        raise HTTPException(status_code=404, detail="Action not found.")
    return ActionRecord(
        id=row["id"],
        message_id=row["message_id"],
        type=row["type"],
        risk=row["risk"],
        status=row["status"],
        payload=json.loads(row["payload_json"]),
        guardian_verdict=row["guardian_verdict"],
        result=json.loads(row["result_json"]) if row["result_json"] else None,
    )


def _write_audit(
    connection: sqlite3.Connection,
    actor: str,
    event: str,
    details: dict[str, object],
) -> None:
    connection.execute(
        """
        INSERT INTO audit_log (time, actor, event, details_json)
        VALUES (?, ?, ?, ?)
        """,
        (
            datetime.now(timezone.utc).isoformat(),
            actor,
            event,
            json.dumps(details),
        ),
    )


def _oauth_failure_detail(error: Exception) -> str:
    if isinstance(error, OAuth2Error):
        error_code = getattr(error, "error", None)
        if error_code == "invalid_client":
            return (
                "Google rejected the OAuth client. Check that GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET belong to the same Web application client."
            )
        if error_code == "invalid_grant":
            return (
                "Google rejected the authorization code. Check that GOOGLE_REDIRECT_URI "
                "exactly matches the registered callback, then start Connect Google again."
            )
        if isinstance(error_code, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", error_code):
            return f"Google rejected the OAuth token exchange ({error_code})."
    if isinstance(error, RequestException) and error.response is not None:
        return (
            "Google's token endpoint returned HTTP "
            f"{error.response.status_code}. Check the OAuth client credentials and callback URI."
        )
    return (
        "Google authorization failed during token exchange. Check the server log, "
        "OAuth client credentials, and exact callback URI."
    )


def _remove_gmail_message(connection: sqlite3.Connection, message_id: str) -> None:
    connection.execute(
        """
        UPDATE messages SET source = 'legacy'
        WHERE id = ? AND source = 'gmail'
          AND EXISTS (SELECT 1 FROM actions WHERE actions.message_id = messages.id)
        """,
        (message_id,),
    )
    connection.execute(
        "DELETE FROM messages WHERE id = ? AND source = 'gmail'",
        (message_id,),
    )


class GoogleWorkspaceProvider(Protocol):
    @property
    def oauth_configured(self) -> bool: ...

    @property
    def token_path(self) -> Path: ...

    def fetch_inbox(
        self, start_history_id: str | None
    ) -> GmailInboxChanges: ...

    def connected_email(self) -> str | None: ...

    def granted_scopes(self) -> list[str]: ...

    def create_oauth_flow(self) -> Any: ...

    def save_credentials(self, credentials: Any) -> None: ...

    def list_calendar_events(
        self, start: datetime | None = None, end: datetime | None = None
    ) -> list[CalendarEvent]: ...

    def create_draft(
        self,
        thread_id: str | None,
        to: str,
        subject: str,
        body: str,
        approval_id: str,
        approval_is_valid: Any,
    ) -> str: ...

    def create_calendar_event(
        self,
        title: str,
        start: datetime,
        end: datetime,
        attendees: list[str],
        approval_id: str,
        approval_is_valid: Any,
    ) -> str: ...


class OllamaBriefProvider(Protocol):
    def create_brief(self, email: EmailMessage) -> MailBrief: ...


class AgentWorkflowProvider(Protocol):
    def run(
        self,
        connection: sqlite3.Connection,
        email: EmailMessage,
    ) -> AgentWorkflowResponse: ...


def create_app(
    database_path: str | Path | None = None,
    workspace: GoogleWorkspaceProvider | None = None,
    ollama_client: OllamaBriefProvider | None = None,
    workflow_runner: AgentWorkflowProvider | None = None,
) -> FastAPI:
    db_path = database_path or os.getenv("DECISION_INBOX_DB_PATH", str(DEFAULT_DB_PATH))
    connection = connect(db_path)
    initialize(connection)
    google_workspace = workspace or GoogleWorkspace()
    brief_provider = ollama_client or OllamaClient()
    agent_workflow = workflow_runner or DecisionInboxWorkflow(OllamaClient())
    app = FastAPI(
        title="Decision Inbox",
        description=(
            "Local-first inbox feed with full Gmail messages and approval-gated "
            "Gmail draft and Calendar event creation."
        ),
        version="0.2.0",
    )
    app.state.database = connection
    app.state.google_workspace = google_workspace
    app.state.ollama_client = brief_provider
    app.state.workflow_runner = agent_workflow
    app.state.oauth_flows = {}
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
    def sync_gmail() -> SyncResponse:
        history_row = connection.execute(
            "SELECT value FROM sync_state WHERE key = 'gmail_history_id'"
        ).fetchone()
        start_history_id = history_row["value"] if history_row else None
        try:
            changes = google_workspace.fetch_inbox(start_history_id)
        except GoogleNotConnectedError as error:
            raise HTTPException(status_code=401, detail=str(error)) from error
        except GoogleIntegrationError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error

        now = datetime.now(timezone.utc).isoformat()
        try:
            with connection:
                if changes.full_sync:
                    connection.execute(
                        """
                        UPDATE messages SET source = 'legacy'
                        WHERE source = 'gmail'
                          AND id IN (
                              SELECT message_id FROM actions
                              WHERE message_id IS NOT NULL
                          )
                        """
                    )
                    connection.execute("DELETE FROM messages WHERE source = 'gmail'")
                for removed_id in changes.removed_ids:
                    _remove_gmail_message(connection, removed_id)
                for email in changes.messages:
                    verdict = inspect_untrusted_text(
                        f"{email.subject}\n{email.body_text}"
                    ).verdict
                    connection.execute(
                        """
                        INSERT INTO messages
                            (id, thread_id, sender, recipients, subject, body_text,
                             received_at, guardian_verdict, source)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'gmail')
                        ON CONFLICT(id) DO UPDATE SET
                            thread_id = excluded.thread_id,
                            sender = excluded.sender,
                            recipients = excluded.recipients,
                            subject = excluded.subject,
                            body_text = excluded.body_text,
                            received_at = excluded.received_at,
                            guardian_verdict = excluded.guardian_verdict,
                            source = excluded.source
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

                stored_rows = connection.execute(
                    """
                    SELECT id, thread_id, sender, recipients, subject, body_text, received_at
                    FROM messages WHERE source = 'gmail'
                    """
                ).fetchall()
                ranked: list[tuple[EmailMessage, PriorityScore, str]] = []
                blocked_count = 0
                for row in stored_rows:
                    email = EmailMessage(
                        id=row["id"],
                        thread_id=row["thread_id"],
                        sender=row["sender"],
                        recipients=json.loads(row["recipients"]),
                        subject=row["subject"],
                        body_text=row["body_text"],
                        received_at=row["received_at"],
                    )
                    verdict = inspect_untrusted_text(
                        f"{email.subject}\n{email.body_text}"
                    ).verdict
                    if verdict == "blocked":
                        blocked_count += 1
                    else:
                        ranked.append((email, priority_score(email), verdict))

                ranked.sort(
                    key=lambda item: (-item[1].score, item[0].received_at, item[0].id)
                )
                connection.execute("DELETE FROM rankings")
                for rank, (email, score_result, _) in enumerate(ranked, start=1):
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
                connection.execute(
                    """
                    INSERT INTO sync_state (key, value)
                    VALUES ('gmail_history_id', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (changes.history_id,),
                )
        except sqlite3.Error as error:
            raise HTTPException(status_code=500, detail="Could not persist inbox ranking") from error
        return SyncResponse(
            source="gmail",
            imported=len(changes.messages),
            ranked=len(ranked),
            blocked=blocked_count,
        )

    @app.get("/auth/status", response_model=AuthStatus)
    def auth_status() -> AuthStatus:
        authenticated = google_workspace.token_path.exists()
        connected_email = None
        granted_scopes: list[str] = []
        if authenticated:
            try:
                connected_email = google_workspace.connected_email()
                granted_scopes = google_workspace.granted_scopes()
            except GoogleNotConnectedError:
                authenticated = False
            except GoogleIntegrationError as error:
                raise HTTPException(status_code=502, detail=str(error)) from error
        return AuthStatus(
            authenticated=authenticated,
            google_oauth_configured=google_workspace.oauth_configured,
            connected_email=connected_email,
            granted_scopes=granted_scopes,
            missing_scopes=[
                scope for scope in REQUESTED_SCOPES if scope not in granted_scopes
            ]
            if authenticated
            else [],
        )

    @app.get("/auth/google/start")
    def start_google_oauth() -> RedirectResponse:
        try:
            flow = google_workspace.create_oauth_flow()
            authorization_url, state = flow.authorization_url(
                access_type="offline",
                include_granted_scopes="true",
                prompt="consent",
            )
        except GoogleIntegrationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        app.state.oauth_flows[state] = flow
        return RedirectResponse(authorization_url, status_code=302)

    @app.get("/auth/google/callback")
    def finish_google_oauth(
        request: Request,
        state: str,
        code: str | None = None,
        error: str | None = None,
    ) -> RedirectResponse:
        flow = app.state.oauth_flows.pop(state, None)
        if flow is None:
            raise HTTPException(status_code=400, detail="OAuth state is invalid or expired.")
        if error or not code:
            raise HTTPException(status_code=400, detail="Google authorization was not completed.")
        try:
            flow.fetch_token(authorization_response=str(request.url))
        except (OAuth2Error, RequestException, OSError, ValueError) as oauth_error:
            logger.warning(
                "Google OAuth token exchange failed (%s)",
                type(oauth_error).__name__,
            )
            raise HTTPException(
                status_code=502,
                detail=_oauth_failure_detail(oauth_error),
            ) from oauth_error
        try:
            google_workspace.save_credentials(flow.credentials)
        except OSError as save_error:
            logger.error(
                "Google OAuth succeeded but token persistence failed (%s)",
                type(save_error).__name__,
            )
            raise HTTPException(
                status_code=500,
                detail=(
                    "Google authorized successfully, but the token could not be saved. "
                    "Check GOOGLE_TOKEN_PATH and its folder permissions."
                ),
            ) from save_error
        return RedirectResponse("/", status_code=303)

    @app.get("/calendar/events", response_model=CalendarEventsResponse)
    def calendar_events(
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> CalendarEventsResponse:
        try:
            events = google_workspace.list_calendar_events(start, end)
        except GoogleNotConnectedError as error:
            raise HTTPException(status_code=401, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except GoogleIntegrationError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        return CalendarEventsResponse(events=events)

    @app.get("/actions", response_model=ActionListResponse)
    def list_actions(
        status: Annotated[
            str,
            Query(
                pattern="^(proposed|approved|rejected|executing|executed|failed|all)$"
            ),
        ] = "proposed",
    ) -> ActionListResponse:
        if status == "all":
            rows = connection.execute(
                "SELECT * FROM actions ORDER BY created_at DESC"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM actions WHERE status = ? ORDER BY created_at DESC",
                (status,),
            ).fetchall()
        return ActionListResponse(actions=[_action_record(row) for row in rows])

    @app.get("/audit")
    def get_audit_log() -> list[dict[str, object]]:
        rows = connection.execute(
            "SELECT time, actor, event, details_json FROM audit_log ORDER BY id"
        ).fetchall()
        return [
            {
                "time": row["time"],
                "actor": row["actor"],
                "event": row["event"],
                "details": json.loads(row["details_json"]),
            }
            for row in rows
        ]

    @app.post("/actions", response_model=ActionRecord, status_code=201)
    def propose_action(proposal: ActionProposal) -> ActionRecord:
        if isinstance(proposal, DraftReplyProposal):
            message = connection.execute(
                """
                SELECT id, thread_id, sender, subject, guardian_verdict
                FROM messages WHERE id = ? AND source = 'gmail'
                """,
                (proposal.message_id,),
            ).fetchone()
            if message is None or message["guardian_verdict"] == "blocked":
                raise HTTPException(
                    status_code=404, detail="A clean Gmail message is required for a draft."
                )
            recipient = parseaddr(message["sender"])[1]
            if not _is_email_address(recipient):
                raise HTTPException(
                    status_code=422, detail="The source message has no valid reply address."
                )
            subject = proposal.subject or message["subject"]
            if "\r" in subject or "\n" in subject:
                raise HTTPException(
                    status_code=422, detail="Reply subject must be a single line."
                )
            if not subject.lower().startswith("re:"):
                subject = f"Re: {subject}"
            payload: dict[str, object] = {
                "thread_id": message["thread_id"],
                "to": recipient,
                "subject": subject,
                "body": proposal.body,
            }
            message_id = proposal.message_id
            action_type = "draft_reply"
            risk = "low"
            content_to_scan = f"{subject}\n{proposal.body}"
        elif isinstance(proposal, EmailDraftProposal):
            if not _is_email_address(proposal.to):
                raise HTTPException(
                    status_code=422, detail="Enter a valid recipient email address."
                )
            if "\r" in proposal.subject or "\n" in proposal.subject:
                raise HTTPException(
                    status_code=422, detail="Email subject must be a single line."
                )
            payload = {
                "thread_id": None,
                "to": proposal.to,
                "subject": proposal.subject,
                "body": proposal.body,
            }
            message_id = None
            action_type = "email_draft"
            risk = "low"
            content_to_scan = f"{proposal.subject}\n{proposal.body}"
        else:
            if any(
                not _is_email_address(attendee)
                for attendee in proposal.attendees
            ):
                raise HTTPException(
                    status_code=422, detail="Calendar attendees must be valid email addresses."
                )
            payload = {
                "title": proposal.title,
                "start": proposal.start.isoformat(),
                "end": proposal.end.isoformat(),
                "attendees": proposal.attendees,
            }
            message_id = None
            action_type = "calendar_event"
            risk = "high" if proposal.attendees else "medium"
            content_to_scan = proposal.title

        guardian_verdict = inspect_untrusted_text(content_to_scan)
        if guardian_verdict.verdict == "blocked":
            raise HTTPException(
                status_code=422,
                detail="Guardian blocked this action proposal.",
            )

        action_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        try:
            with connection:
                connection.execute(
                    """
                    INSERT INTO actions
                        (id, message_id, type, risk, status, payload_json,
                         guardian_verdict, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'proposed', ?, 'allow', ?, ?)
                    """,
                    (
                        action_id,
                        message_id,
                        action_type,
                        risk,
                        json.dumps(payload),
                        now,
                        now,
                    ),
                )
                _write_audit(
                    connection,
                    actor="user",
                    event="action.proposed",
                    details={"action_id": action_id, "type": action_type, "risk": risk},
                )
        except sqlite3.Error as error:
            raise HTTPException(status_code=500, detail="Could not save action proposal.") from error
        row = connection.execute(
            "SELECT * FROM actions WHERE id = ?", (action_id,)
        ).fetchone()
        return _action_record(row)

    @app.post("/actions/{action_id}/approve", response_model=ActionRecord)
    def approve_action(action_id: str) -> ActionRecord:
        row = connection.execute(
            "SELECT * FROM actions WHERE id = ?", (action_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Action not found.")
        if row["status"] != "proposed":
            raise HTTPException(status_code=409, detail="Only proposed actions can be approved.")
        if row["guardian_verdict"] != "allow":
            raise HTTPException(status_code=403, detail="Guardian did not allow this action.")
        approval_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        try:
            with connection:
                updated = connection.execute(
                    """
                    UPDATE actions SET status = 'approved', approval_id = ?, updated_at = ?
                    WHERE id = ? AND status = 'proposed'
                    """,
                    (approval_id, now, action_id),
                )
                if updated.rowcount != 1:
                    raise HTTPException(
                        status_code=409, detail="Action was already resolved."
                    )
                _write_audit(
                    connection,
                    actor="user",
                    event="action.approved",
                    details={"action_id": action_id},
                )
        except sqlite3.Error as error:
            raise HTTPException(status_code=500, detail="Could not record action approval.") from error
        row = connection.execute(
            "SELECT * FROM actions WHERE id = ?", (action_id,)
        ).fetchone()
        return _action_record(row)

    @app.post("/actions/{action_id}/execute", response_model=ActionRecord)
    def execute_action(action_id: str) -> ActionRecord:
        row = connection.execute(
            "SELECT * FROM actions WHERE id = ?", (action_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Action not found.")
        if row["status"] != "approved" or not row["approval_id"]:
            raise HTTPException(
                status_code=409,
                detail="An action must be approved before it can execute.",
            )

        approval_id = row["approval_id"]
        now = datetime.now(timezone.utc).isoformat()
        try:
            with connection:
                updated = connection.execute(
                    """
                    UPDATE actions SET status = 'executing', updated_at = ?
                    WHERE id = ? AND status = 'approved' AND approval_id = ?
                    """,
                    (now, action_id, approval_id),
                )
                if updated.rowcount != 1:
                    raise HTTPException(
                        status_code=409, detail="Action is already executing or resolved."
                    )
        except sqlite3.Error as error:
            raise HTTPException(status_code=500, detail="Could not start action execution.") from error

        payload = json.loads(row["payload_json"])

        def approval_is_valid(candidate: str) -> bool:
            approved = connection.execute(
                """
                SELECT 1 FROM actions
                WHERE id = ? AND approval_id = ? AND status = 'executing'
                  AND guardian_verdict = 'allow'
                """,
                (action_id, candidate),
            ).fetchone()
            return approved is not None

        try:
            if row["type"] in {"draft_reply", "email_draft"}:
                resource_id = google_workspace.create_draft(
                    thread_id=payload["thread_id"],
                    to=payload["to"],
                    subject=payload["subject"],
                    body=payload["body"],
                    approval_id=approval_id,
                    approval_is_valid=approval_is_valid,
                )
                result = {"draft_id": resource_id}
            else:
                result = {
                    "event_id": google_workspace.create_calendar_event(
                        title=payload["title"],
                        start=datetime.fromisoformat(payload["start"]),
                        end=datetime.fromisoformat(payload["end"]),
                        attendees=payload["attendees"],
                        approval_id=approval_id,
                        approval_is_valid=approval_is_valid,
                    )
                }
        except GoogleNotConnectedError as error:
            with connection:
                connection.execute(
                    "UPDATE actions SET status = 'approved', updated_at = ? WHERE id = ?",
                    (datetime.now(timezone.utc).isoformat(), action_id),
                )
            raise HTTPException(status_code=401, detail=str(error)) from error
        except GoogleIntegrationError as error:
            with connection:
                connection.execute(
                    """
                    UPDATE actions
                    SET status = 'failed', result_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps({"error": str(error)}),
                        datetime.now(timezone.utc).isoformat(),
                        action_id,
                    ),
                )
            raise HTTPException(status_code=502, detail=str(error)) from error

        now = datetime.now(timezone.utc).isoformat()
        try:
            with connection:
                connection.execute(
                    """
                    UPDATE actions
                    SET status = 'executed', result_json = ?, updated_at = ?
                    WHERE id = ? AND status = 'executing'
                    """,
                    (json.dumps(result), now, action_id),
                )
                _write_audit(
                    connection,
                    actor="action-agent",
                    event="action.executed",
                    details={"action_id": action_id, "result": result},
                )
        except sqlite3.Error as error:
            raise HTTPException(
                status_code=500,
                detail="Action completed externally but its result could not be persisted.",
            ) from error
        row = connection.execute(
            "SELECT * FROM actions WHERE id = ?", (action_id,)
        ).fetchone()
        return _action_record(row)

    @app.post("/actions/{action_id}/reject", response_model=ActionRecord)
    def reject_action(action_id: str) -> ActionRecord:
        now = datetime.now(timezone.utc).isoformat()
        try:
            with connection:
                updated = connection.execute(
                    """
                    UPDATE actions SET status = 'rejected', updated_at = ?
                    WHERE id = ? AND status = 'proposed'
                    """,
                    (now, action_id),
                )
                if updated.rowcount != 1:
                    exists = connection.execute(
                        "SELECT 1 FROM actions WHERE id = ?", (action_id,)
                    ).fetchone()
                    if exists is None:
                        raise HTTPException(status_code=404, detail="Action not found.")
                    raise HTTPException(
                        status_code=409, detail="Only proposed actions can be rejected."
                    )
                _write_audit(
                    connection,
                    actor="user",
                    event="action.rejected",
                    details={"action_id": action_id},
                )
        except sqlite3.Error as error:
            raise HTTPException(status_code=500, detail="Could not reject action.") from error
        row = connection.execute(
            "SELECT * FROM actions WHERE id = ?", (action_id,)
        ).fetchone()
        return _action_record(row)

    @app.get("/feed", response_model=FeedResponse)
    def get_feed(
        cursor: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int | None, Query(ge=1, le=10)] = None,
        received_on: Date | None = None,
        timezone_offset_minutes: Annotated[int, Query(ge=-840, le=840)] = 0,
    ) -> FeedResponse:
        page_size = 5 if cursor == 0 else 10
        if limit is not None and limit != page_size:
            raise HTTPException(
                status_code=422,
                detail=f"Page size must be {page_size} for cursor {cursor}",
            )
        date_filter = ""
        parameters: list[object] = [cursor]
        if received_on is not None:
            local_time_modifier = f"{-timezone_offset_minutes:+d} minutes"
            date_filter = "AND date(m.received_at, ?) = ?"
            parameters.extend([local_time_modifier, received_on.isoformat()])
        parameters.append(page_size + 1)
        rows = connection.execute(
            f"""
            SELECT r.rank, m.id, m.subject, m.received_at,
                   m.guardian_verdict, r.reason, r.score
            FROM rankings AS r
            JOIN messages AS m ON m.id = r.message_id
            WHERE m.source = 'gmail' AND m.guardian_verdict != 'blocked' AND r.rank > ?
              {date_filter}
            ORDER BY r.rank
            LIMIT ?
            """,
            parameters,
        ).fetchall()
        has_more = len(rows) > page_size
        page_rows = rows[:page_size]
        items = [
            FeedItem(
                rank=row["rank"],
                message_id=row["id"],
                title=row["subject"],
                received_at=row["received_at"],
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
            SELECT id, sender, recipients, subject, body_text, received_at,
                   guardian_verdict
            FROM messages WHERE id = ? AND source = 'gmail'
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
            sender=row["sender"],
            recipients=json.loads(row["recipients"]),
            received_at=row["received_at"],
            citations=[{"source_id": row["id"], "quote": row["body_text"]}],
        )

    @app.get("/cards/{message_id}/brief", response_model=MailBrief)
    def get_mail_brief(message_id: str) -> MailBrief:
        row = connection.execute(
            """
            SELECT id, thread_id, sender, recipients, subject, body_text, received_at,
                   guardian_verdict
            FROM messages WHERE id = ? AND source = 'gmail'
            """,
            (message_id,),
        ).fetchone()
        if row is None or row["guardian_verdict"] == "blocked":
            raise HTTPException(status_code=404, detail="Message not found.")
        email = EmailMessage(
            id=row["id"],
            thread_id=row["thread_id"],
            sender=row["sender"],
            recipients=json.loads(row["recipients"]),
            subject=row["subject"],
            body_text=row["body_text"],
            received_at=row["received_at"],
        )
        try:
            return brief_provider.create_brief(email)
        except OllamaIntegrationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @app.post(
        "/cards/{message_id}/workflow",
        response_model=AgentWorkflowResponse,
    )
    def run_agent_workflow(message_id: str) -> AgentWorkflowResponse:
        row = connection.execute(
            """
            SELECT id, thread_id, sender, recipients, subject, body_text, received_at,
                   guardian_verdict
            FROM messages WHERE id = ? AND source = 'gmail'
            """,
            (message_id,),
        ).fetchone()
        if row is None or row["guardian_verdict"] == "blocked":
            raise HTTPException(status_code=404, detail="Message not found.")
        email = EmailMessage(
            id=row["id"],
            thread_id=row["thread_id"],
            sender=row["sender"],
            recipients=json.loads(row["recipients"]),
            subject=row["subject"],
            body_text=row["body_text"],
            received_at=row["received_at"],
        )
        try:
            return agent_workflow.run(connection, email)
        except OllamaIntegrationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except sqlite3.Error as error:
            raise HTTPException(
                status_code=500, detail="Could not retrieve safe email context."
            ) from error

    return app


app = create_app()
