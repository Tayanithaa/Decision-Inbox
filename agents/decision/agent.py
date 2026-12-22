from __future__ import annotations

from typing import Protocol

from schemas.models import Citation, DecisionAnalysis, EmailMessage, MailBrief


class DecisionProvider(Protocol):
    def create_decision(
        self,
        email: EmailMessage,
        triage: MailBrief,
        context: list[Citation],
    ) -> DecisionAnalysis: ...


class DecisionAgent:
    def __init__(self, provider: DecisionProvider) -> None:
        self.provider = provider

    def decide(
        self,
        email: EmailMessage,
        triage: MailBrief,
        context: list[Citation],
    ) -> DecisionAnalysis:
        return self.provider.create_decision(email, triage, context)
