from __future__ import annotations

import base64
import html
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from email.header import decode_header, make_header
from email.message import EmailMessage as MimeEmailMessage
from email.utils import getaddresses
from pathlib import Path
from typing import Any, Callable

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from schemas.models import CalendarEvent, EmailMessage

GMAIL_READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CALENDAR_READ_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
GMAIL_DRAFT_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
CALENDAR_WRITE_SCOPE = "https://www.googleapis.com/auth/calendar.events"
REQUESTED_SCOPES = [
    GMAIL_READ_SCOPE,
    CALENDAR_READ_SCOPE,
    GMAIL_DRAFT_SCOPE,
    CALENDAR_WRITE_SCOPE,
]
_TAG_PATTERN = re.compile(r"<[^>]*>")


class GoogleIntegrationError(RuntimeError):
    pass


class GoogleNotConnectedError(GoogleIntegrationError):
    pass


@dataclass(frozen=True)
class GmailInboxChanges:
    messages: list[EmailMessage]
    removed_ids: set[str]
    history_id: str
    full_sync: bool


class GoogleWorkspace:
    def __init__(self) -> None:
        self.client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
        self.client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
        self.redirect_uri = os.getenv(
            "GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback"
        ).strip()
        self.token_path = Path(
            os.getenv("GOOGLE_TOKEN_PATH", "./data/google-token.json")
        ).expanduser()
        self.gmail_query = os.getenv("GMAIL_SYNC_QUERY", "in:inbox").strip()

    @property
    def oauth_configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.redirect_uri)

    def _client_config(self) -> dict[str, Any]:
        if not self.oauth_configured:
            raise GoogleIntegrationError(
                "Google OAuth is not configured. Set GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET in the local .env file."
            )
        return {
            "web": {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [self.redirect_uri],
            }
        }

    def create_oauth_flow(self, state: str | None = None) -> Flow:
        flow = Flow.from_client_config(
            self._client_config(),
            scopes=REQUESTED_SCOPES,
            state=state,
        )
        flow.redirect_uri = self.redirect_uri
        return flow

    def save_credentials(self, credentials: Credentials) -> None:
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary_path = tempfile.mkstemp(
            dir=self.token_path.parent, prefix=".google-token-"
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as token_file:
                token_file.write(credentials.to_json())
            os.replace(temporary_path, self.token_path)
        except OSError:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass
            raise

    def credentials(self) -> Credentials:
        if not self.token_path.exists():
            raise GoogleNotConnectedError("Connect a Google account before syncing.")
        try:
            credentials = Credentials.from_authorized_user_file(
                str(self.token_path)
            )
            if credentials.expired and credentials.refresh_token:
                credentials.refresh(Request())
                self.save_credentials(credentials)
            if not credentials.valid:
                raise GoogleNotConnectedError(
                    "Google authorization expired. Reconnect your Google account."
                )
            return credentials
        except RefreshError as error:
            raise GoogleNotConnectedError(
                "Google authorization expired or was revoked. Reconnect your account."
            ) from error
        except (OSError, ValueError) as error:
            raise GoogleIntegrationError(
                "The saved Google token is unreadable. Remove the local token file "
                "and reconnect."
            ) from error

    def _credentials_with_scope(self, required_scope: str) -> Credentials:
        credentials = self.credentials()
        granted_scopes = set(credentials.scopes or [])
        if required_scope not in granted_scopes:
            raise GoogleNotConnectedError(
                "Google authorization is missing a required permission. "
                "Reconnect your Google account and grant the requested access."
            )
        return credentials

    def connected_email(self) -> str | None:
        try:
            response = (
                build(
                    "gmail",
                    "v1",
                    credentials=self._credentials_with_scope(GMAIL_READ_SCOPE),
                    cache_discovery=False,
                )
                .users()
                .getProfile(userId="me")
                .execute()
            )
            return response.get("emailAddress")
        except HttpError as error:
            raise GoogleIntegrationError("Could not read the connected Gmail profile.") from error

    def granted_scopes(self) -> list[str]:
        try:
            credentials = self.credentials()
            return list(credentials.scopes or [])
        except GoogleNotConnectedError:
            return []

    def fetch_inbox(self, start_history_id: str | None) -> GmailInboxChanges:
        gmail = build(
            "gmail",
            "v1",
            credentials=self._credentials_with_scope(GMAIL_READ_SCOPE),
            cache_discovery=False,
        )
        try:
            baseline_history_id = str(
                gmail.users().getProfile(userId="me").execute()["historyId"]
            )
            full_sync = not start_history_id
            removed_ids: set[str] = set()
            if start_history_id:
                try:
                    message_ids, removed_ids, next_history_id = self._changed_message_ids(
                        gmail, start_history_id
                    )
                except HttpError as error:
                    if error.resp.status != 404:
                        raise
                    message_ids = self._inbox_message_ids(gmail)
                    next_history_id = baseline_history_id
                    full_sync = True
            else:
                message_ids = self._inbox_message_ids(gmail)
                next_history_id = baseline_history_id

            messages = [
                self._get_message(gmail, message_id)
                for message_id in message_ids
            ]
            return GmailInboxChanges(
                messages=messages,
                removed_ids=removed_ids,
                history_id=next_history_id,
                full_sync=full_sync,
            )
        except HttpError as error:
            raise GoogleIntegrationError(
                f"Gmail API request failed with status {error.resp.status}."
            ) from error
        except (KeyError, TypeError, ValueError) as error:
            raise GoogleIntegrationError("Gmail returned an invalid message response.") from error

    def _inbox_message_ids(self, gmail: Any) -> list[str]:
        message_ids: list[str] = []
        page_token: str | None = None
        while True:
            response = (
                gmail.users()
                .messages()
                .list(
                    userId="me",
                    q=self.gmail_query,
                    maxResults=500,
                    pageToken=page_token,
                )
                .execute()
            )
            message_ids.extend(
                item["id"] for item in response.get("messages", []) if "id" in item
            )
            page_token = response.get("nextPageToken")
            if not page_token:
                return message_ids

    def _changed_message_ids(
        self, gmail: Any, history_id: str
    ) -> tuple[list[str], set[str], str]:
        message_ids: set[str] = set()
        removed_ids: set[str] = set()
        page_token: str | None = None
        latest_history_id = history_id
        while True:
            response = (
                gmail.users()
                .history()
                .list(
                    userId="me",
                    startHistoryId=history_id,
                    historyTypes=[
                        "messageAdded",
                        "messageDeleted",
                        "labelAdded",
                        "labelRemoved",
                    ],
                    pageToken=page_token,
                )
                .execute()
            )
            latest_history_id = str(response.get("historyId", latest_history_id))
            for record in response.get("history", []):
                for entry in record.get("messagesAdded", []):
                    message = entry.get("message", {})
                    if message.get("id") and "INBOX" in message.get("labelIds", []):
                        message_ids.add(message["id"])
                        removed_ids.discard(message["id"])
                for entry in record.get("messagesDeleted", []):
                    message = entry.get("message", {})
                    if message.get("id"):
                        removed_ids.add(message["id"])
                        message_ids.discard(message["id"])
                for entry in record.get("labelsAdded", []):
                    message = entry.get("message", {})
                    if message.get("id") and "INBOX" in entry.get("labelIds", []):
                        message_ids.add(message["id"])
                        removed_ids.discard(message["id"])
                for entry in record.get("labelsRemoved", []):
                    message = entry.get("message", {})
                    if message.get("id") and "INBOX" in entry.get("labelIds", []):
                        removed_ids.add(message["id"])
                        message_ids.discard(message["id"])
            page_token = response.get("nextPageToken")
            if not page_token:
                return sorted(message_ids), removed_ids, latest_history_id

    def _get_message(self, gmail: Any, message_id: str) -> EmailMessage:
        message = (
            gmail.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
        payload = message.get("payload", {})
        headers = {
            str(header.get("name", "")).lower(): _decode_header(
                str(header.get("value", ""))
            )
            for header in payload.get("headers", [])
        }
        received_ms = int(message.get("internalDate", "0"))
        received_at = datetime.fromtimestamp(received_ms / 1000, tz=timezone.utc)
        return EmailMessage(
            id=message["id"],
            thread_id=message.get("threadId", message["id"]),
            sender=headers.get("from") or "unknown sender",
            recipients=_split_recipients(headers.get("to", "")),
            subject=headers.get("subject") or "(no subject)",
            body_text=_message_body(payload),
            received_at=received_at,
        )

    def list_calendar_events(
        self, start: datetime | None = None, end: datetime | None = None
    ) -> list[CalendarEvent]:
        now = datetime.now(timezone.utc)
        start_time = start or now
        end_time = end or (start_time + timedelta(days=30))
        if start_time.tzinfo is None or end_time.tzinfo is None:
            raise ValueError("Calendar query datetimes must include a timezone.")
        if end_time <= start_time:
            raise ValueError("Calendar query end must be after start.")

        calendar = build(
            "calendar",
            "v3",
            credentials=self._credentials_with_scope(CALENDAR_READ_SCOPE),
            cache_discovery=False,
        )
        try:
            response = (
                calendar.events()
                .list(
                    calendarId="primary",
                    timeMin=start_time.isoformat(),
                    timeMax=end_time.isoformat(),
                    maxResults=250,
                    singleEvents=True,
                    orderBy="startTime",
                )
                .execute()
            )
            return [
                event
                for item in response.get("items", [])
                if (event := _calendar_event(item)) is not None
            ]
        except HttpError as error:
            raise GoogleIntegrationError(
                f"Calendar API request failed with status {error.resp.status}."
            ) from error

    def create_draft(
        self,
        thread_id: str | None,
        to: str,
        subject: str,
        body: str,
        approval_id: str,
        approval_is_valid: Callable[[str], bool],
    ) -> str:
        if not approval_id or not approval_is_valid(approval_id):
            raise GoogleIntegrationError("Draft creation requires a valid approved action.")
        gmail = build(
            "gmail",
            "v1",
            credentials=self._credentials_with_scope(GMAIL_DRAFT_SCOPE),
            cache_discovery=False,
        )
        mime_message = MimeEmailMessage()
        mime_message["To"] = to
        mime_message["Subject"] = subject
        mime_message.set_content(body)
        raw_message = base64.urlsafe_b64encode(mime_message.as_bytes()).decode("ascii")
        try:
            response = (
                gmail.users()
                .drafts()
                .create(
                    userId="me",
                    body={
                        "message": {
                            **({"threadId": thread_id} if thread_id else {}),
                            "raw": raw_message,
                        }
                    },
                )
                .execute()
            )
            return str(response["id"])
        except HttpError as error:
            raise GoogleIntegrationError(
                f"Gmail draft creation failed with status {error.resp.status}."
            ) from error

    def create_calendar_event(
        self,
        title: str,
        start: datetime,
        end: datetime,
        attendees: list[str],
        approval_id: str,
        approval_is_valid: Callable[[str], bool],
    ) -> str:
        if not approval_id or not approval_is_valid(approval_id):
            raise GoogleIntegrationError("Event creation requires a valid approved action.")
        if start.tzinfo is None or end.tzinfo is None or end <= start:
            raise ValueError("Calendar event requires a valid timezone-aware time range.")
        calendar = build(
            "calendar",
            "v3",
            credentials=self._credentials_with_scope(CALENDAR_WRITE_SCOPE),
            cache_discovery=False,
        )
        event = {
            "summary": title,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": end.isoformat()},
            "attendees": [{"email": attendee} for attendee in attendees],
        }
        try:
            response = (
                calendar.events()
                .insert(calendarId="primary", body=event, sendUpdates="none")
                .execute()
            )
            return str(response["id"])
        except HttpError as error:
            raise GoogleIntegrationError(
                f"Calendar event creation failed with status {error.resp.status}."
            ) from error


def _decode_header(value: str) -> str:
    return str(make_header(decode_header(value)))


def _split_recipients(value: str) -> list[str]:
    return [
        address
        for _, address in getaddresses([value])
        if address
    ]


def _message_body(payload: dict[str, Any]) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    def collect(part: dict[str, Any]) -> None:
        mime_type = part.get("mimeType")
        body_data = part.get("body", {}).get("data")
        if body_data:
            decoded = base64.urlsafe_b64decode(body_data + "=" * (-len(body_data) % 4))
            text = decoded.decode("utf-8", errors="replace")
            if mime_type == "text/plain":
                plain_parts.append(text)
            elif mime_type == "text/html":
                html_parts.append(_TAG_PATTERN.sub(" ", html.unescape(text)))
        for child in part.get("parts", []):
            collect(child)

    collect(payload)
    return "\n".join(plain_parts or html_parts).strip()


def _calendar_event(item: dict[str, Any]) -> CalendarEvent | None:
    start_value = item.get("start", {})
    end_value = item.get("end", {})
    try:
        if start_value.get("dateTime") and end_value.get("dateTime"):
            start = datetime.fromisoformat(
                start_value["dateTime"].replace("Z", "+00:00")
            )
            end = datetime.fromisoformat(end_value["dateTime"].replace("Z", "+00:00"))
            all_day = False
        elif start_value.get("date") and end_value.get("date"):
            start_day = date.fromisoformat(start_value["date"])
            end_day = date.fromisoformat(end_value["date"])
            start = datetime.combine(start_day, time.min, tzinfo=timezone.utc)
            end = datetime.combine(end_day, time.min, tzinfo=timezone.utc)
            all_day = True
        else:
            return None
    except (TypeError, ValueError):
        return None
    return CalendarEvent(
        id=item.get("id", ""),
        summary=item.get("summary", "(no title)"),
        start=start,
        end=end,
        all_day=all_day,
        attendees=[
            attendee["email"]
            for attendee in item.get("attendees", [])
            if attendee.get("email")
        ],
        html_link=item.get("htmlLink"),
    )
