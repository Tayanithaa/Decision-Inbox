import json
from contextlib import nullcontext
from unittest.mock import patch
from urllib.error import URLError

import pytest

from integrations.ollama import OllamaClient, OllamaIntegrationError
from schemas.models import EmailMessage


class FakeResponse:
    def __init__(self, content: dict[str, object]) -> None:
        self.content = content

    def read(self) -> bytes:
        return json.dumps(self.content).encode("utf-8")


def build_email() -> EmailMessage:
    return EmailMessage(
        id="message-1",
        thread_id="thread-1",
        sender="sender@example.test",
        recipients=["user@example.test"],
        subject="Please reply by Friday",
        body_text="Please review and reply by Friday.",
        received_at="2027-01-01T10:00:00+00:00",
    )


def ollama_response(evidence: list[str]) -> dict[str, object]:
    analysis = {
        "summary": "Review and reply by Friday.",
        "reply_needed": True,
        "action_items": ["Review"],
        "due_dates": ["Friday"],
        "evidence": evidence,
    }
    return {"message": {"content": json.dumps(analysis)}}


def test_ollama_brief_requires_exact_source_evidence() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    with patch(
        "integrations.ollama.urlopen",
        return_value=nullcontext(FakeResponse(ollama_response(["reply by Friday"]))),
    ):
        brief = client.create_brief(build_email())

    assert brief.summary == "Review and reply by Friday."
    assert brief.citations[0].quote == "reply by Friday"


def test_ollama_brief_rejects_unverifiable_evidence() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    with patch(
        "integrations.ollama.urlopen",
        return_value=nullcontext(
            FakeResponse(ollama_response(["The user approved this"]))
        ),
    ):
        with pytest.raises(OllamaIntegrationError, match="does not exactly match"):
            client.create_brief(build_email())


def test_ollama_connection_failure_is_actionable() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    with patch("integrations.ollama.urlopen", side_effect=URLError("offline")):
        with pytest.raises(OllamaIntegrationError, match="Could not reach Ollama"):
            client.create_brief(build_email())
