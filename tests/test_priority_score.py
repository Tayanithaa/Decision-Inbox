from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from schemas.models import EmailMessage
from tools.priority_score import priority_score


def email(subject: str, body: str, sender: str = "person@example.test") -> EmailMessage:
    return EmailMessage(
        id="m-1",
        thread_id="t-1",
        sender=sender,
        recipients=["user@example.test"],
        subject=subject,
        body_text=body,
        received_at=datetime(2026, 12, 20, tzinfo=timezone.utc),
    )


def test_deadline_and_decision_raise_score() -> None:
    result = priority_score(email("Approval by Friday", "Please approve this today."))
    assert result.score > 0.8
    assert result.features.has_deadline
    assert result.features.needs_response


def test_automated_newsletter_is_downranked() -> None:
    result = priority_score(
        email("Weekly newsletter", "Unsubscribe for more.", "newsletter@example.test")
    )
    assert result.score == 0
    assert result.features.is_automated


def test_malformed_email_is_rejected() -> None:
    with pytest.raises(ValidationError):
        EmailMessage.model_validate({"id": "missing-fields"})
