from __future__ import annotations

from typing import Protocol

from schemas.models import EmailMessage, MailBrief


class TriageProvider(Protocol):
    def create_brief(self, email: EmailMessage) -> MailBrief: ...


class TriageAgent:
    def __init__(self, provider: TriageProvider) -> None:
        self.provider = provider

    def analyze(self, email: EmailMessage) -> MailBrief:
        return self.provider.create_brief(email)
