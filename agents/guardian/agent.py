from __future__ import annotations

from schemas.models import EmailMessage, GuardianAssessment
from tools.guardian import inspect_untrusted_text


class GuardianAgent:
    def inspect_email(self, email: EmailMessage) -> GuardianAssessment:
        verdict = inspect_untrusted_text(f"{email.subject}\n{email.body_text}")
        return GuardianAssessment(
            verdict=verdict.verdict,
            reasons=verdict.reasons,
        )

    def inspect_generated_text(self, text: str) -> GuardianAssessment:
        verdict = inspect_untrusted_text(text)
        return GuardianAssessment(
            verdict=verdict.verdict,
            reasons=verdict.reasons,
        )
