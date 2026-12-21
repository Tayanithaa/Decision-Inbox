import base64
import json
from datetime import datetime, timezone

from integrations.google_workspace import (
    GoogleIntegrationError,
    GoogleNotConnectedError,
    GoogleWorkspace,
    _calendar_event,
    _message_body,
    _split_recipients,
)


def test_google_oauth_requires_credentials_from_environment(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    workspace = GoogleWorkspace()
    workspace.token_path = tmp_path / "token.json"

    try:
        workspace.create_oauth_flow()
    except GoogleIntegrationError as error:
        assert "GOOGLE_CLIENT_ID" in str(error)
    else:
        raise AssertionError("OAuth must not start without configured credentials")


def test_message_body_prefers_plain_text_and_decodes_nested_mime_parts() -> None:
    encoded_plain = base64.urlsafe_b64encode(b"Hello from Gmail").decode().rstrip("=")
    encoded_html = base64.urlsafe_b64encode(b"<p>HTML fallback</p>").decode().rstrip("=")
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "text/html", "body": {"data": encoded_html}},
            {"mimeType": "text/plain", "body": {"data": encoded_plain}},
        ],
    }

    assert _message_body(payload) == "Hello from Gmail"


def test_recipients_and_all_day_events_are_normalized() -> None:
    recipients = _split_recipients("Ada Lovelace <ada@example.test>, bob@example.test")
    event = _calendar_event(
        {
            "id": "event-1",
            "summary": "Holiday",
            "start": {"date": "2026-12-25"},
            "end": {"date": "2026-12-26"},
        }
    )

    assert recipients == ["ada@example.test", "bob@example.test"]
    assert event is not None
    assert event.all_day is True
    assert event.start == datetime(2026, 12, 25, tzinfo=timezone.utc)


def test_workspace_requires_write_scope_before_creating_drafts(tmp_path) -> None:
    workspace = GoogleWorkspace()
    workspace.token_path = tmp_path / "token.json"
    workspace.token_path.write_text(
        json.dumps(
            {
                "token": "test-token",
                "refresh_token": "test-refresh-token",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": "test-client",
                "client_secret": "test-secret",
                "expiry": "2099-01-01T00:00:00Z",
                "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
            }
        ),
        encoding="utf-8",
    )

    try:
        workspace._credentials_with_scope(
            "https://www.googleapis.com/auth/gmail.compose"
        )
    except GoogleNotConnectedError as error:
        assert "missing a required permission" in str(error)
    else:
        raise AssertionError("A read-only Gmail grant must not authorize draft creation")
