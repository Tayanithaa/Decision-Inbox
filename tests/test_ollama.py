import json
from contextlib import nullcontext
from unittest.mock import patch
from urllib.error import URLError

import pytest

from integrations.ollama import OllamaClient, OllamaIntegrationError
from schemas.models import Citation, EmailMessage, MailBrief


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


def ollama_response(evidence: list[int]) -> dict[str, object]:
    analysis = {
        "summary": "Review and reply by Friday.",
        "reply_needed": True,
        "action_items": ["Review"],
        "due_dates": ["Friday"],
        "evidence_indices": evidence,
    }
    return {"message": {"content": json.dumps(analysis)}}


def test_ollama_brief_requires_exact_source_evidence() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    with patch(
        "integrations.ollama.urlopen",
        return_value=nullcontext(FakeResponse(ollama_response([1]))),
    ):
        brief = client.create_brief(build_email())

    assert brief.summary == "Review and reply by Friday."
    assert brief.citations[0].quote == "Please review and reply by Friday."


def test_ollama_brief_rejects_unverifiable_evidence() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    with patch(
        "integrations.ollama.urlopen",
        return_value=nullcontext(
            FakeResponse(ollama_response([99]))
        ),
    ):
        with pytest.raises(OllamaIntegrationError, match="reference that does not exist"):
            client.create_brief(build_email())


def test_ollama_connection_failure_is_actionable() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    with patch("integrations.ollama.urlopen", side_effect=URLError("offline")):
        with pytest.raises(OllamaIntegrationError, match="Could not reach Ollama"):
            client.create_brief(build_email())


def test_ollama_decision_uses_original_source_citations() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    decision = {
        "recommendation": "Reply with the requested update.",
        "options": ["Prepare a draft reply."],
        "suggested_action": "draft_reply",
        "confidence": 0.8,
        "evidence_indices": [1],
    }
    triage = MailBrief(
        summary="The sender requests a reply.",
        reply_needed=True,
        priority="high",
        action_items=["Review"],
        due_dates=["Friday"],
        citations=[Citation(source_id="message-1", quote="Please review and reply by Friday.")],
    )
    with patch(
        "integrations.ollama.urlopen",
        return_value=nullcontext(FakeResponse({"message": {"content": json.dumps(decision)}})),
    ) as open_url:
        result = client.create_decision(build_email(), triage, [])

    assert result.suggested_action == "draft_reply"
    assert result.citations == [
        Citation(source_id="message-1", quote="Please review and reply by Friday.")
    ]
    request_payload = json.loads(open_url.call_args.args[0].data)
    assert "suggested_action" in request_payload["format"]["properties"]
    assert "evidence_indices" in request_payload["format"]["properties"]


def test_ollama_decision_rejects_unknown_evidence_reference() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    decision = {
        "recommendation": "Reply with the requested update.",
        "options": [],
        "suggested_action": "draft_reply",
        "confidence": 0.8,
        "evidence_indices": [500],
    }
    triage = MailBrief(
        summary="The sender requests a reply.",
        reply_needed=True,
        action_items=[],
        due_dates=[],
        citations=[],
    )
    with patch(
        "integrations.ollama.urlopen",
        return_value=nullcontext(FakeResponse({"message": {"content": json.dumps(decision)}})),
    ):
        with pytest.raises(OllamaIntegrationError, match="evidence reference"):
            client.create_decision(build_email(), triage, [])


def test_ollama_decision_reports_invalid_fields_without_response_content() -> None:
    client = OllamaClient()
    client.base_url = "http://localhost:11434"
    client.model = "llama3.2"
    triage = MailBrief(
        summary="The sender requests a reply.",
        reply_needed=True,
        action_items=[],
        due_dates=[],
        citations=[],
    )
    incomplete = {"recommendation": "Please review the request."}
    with patch(
        "integrations.ollama.urlopen",
        return_value=nullcontext(FakeResponse({"message": {"content": json.dumps(incomplete)}})),
    ):
        with pytest.raises(
            OllamaIntegrationError,
            match="suggested_action:missing",
        ) as error:
            client.create_decision(build_email(), triage, [])

    assert "Please review the request" not in str(error.value)
