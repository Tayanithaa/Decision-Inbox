from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EmailMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    thread_id: str = Field(min_length=1)
    sender: str = Field(min_length=1)
    recipients: list[str] = Field(default_factory=list)
    subject: str = Field(min_length=1)
    body_text: str
    received_at: datetime


class ScoreFeatures(BaseModel):
    needs_response: bool
    has_deadline: bool
    sender_not_automated: bool
    has_commitment_language: bool
    is_automated: bool


class PriorityScore(BaseModel):
    score: float = Field(ge=0, le=1)
    features: ScoreFeatures
    reason: str


class FeedItem(BaseModel):
    rank: int
    message_id: str
    title: str
    received_at: datetime
    reason: str
    score: float
    card_status: Literal["pending", "ready", "generating", "failed"]
    guardian_verdict: Literal["clean", "suspicious", "blocked"]


class FeedResponse(BaseModel):
    items: list[FeedItem]
    next_cursor: int | None


class SyncResponse(BaseModel):
    source: Literal["gmail"]
    imported: int
    ranked: int
    blocked: int


class AuthStatus(BaseModel):
    authenticated: bool
    google_oauth_configured: bool
    connected_email: str | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    missing_scopes: list[str] = Field(default_factory=list)


class CalendarEvent(BaseModel):
    id: str
    summary: str
    start: datetime
    end: datetime
    all_day: bool = False
    attendees: list[str] = Field(default_factory=list)
    html_link: str | None = None


class CalendarEventsResponse(BaseModel):
    events: list[CalendarEvent]


class DraftReplyProposal(BaseModel):
    type: Literal["draft_reply"]
    message_id: str
    body: str = Field(min_length=1, max_length=20000)
    subject: str | None = Field(default=None, max_length=500)


class EmailDraftProposal(BaseModel):
    type: Literal["email_draft"]
    to: str = Field(min_length=3, max_length=320)
    subject: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=20000)


class CalendarEventProposal(BaseModel):
    type: Literal["calendar_event"]
    title: str = Field(min_length=1, max_length=500)
    start: datetime
    end: datetime
    attendees: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def validate_time_range(self) -> "CalendarEventProposal":
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("Calendar event start and end must include a timezone.")
        if self.end <= self.start:
            raise ValueError("Calendar event end must be after start.")
        return self


ActionProposal = Annotated[
    Union[DraftReplyProposal, EmailDraftProposal, CalendarEventProposal],
    Field(discriminator="type"),
]


class ActionRecord(BaseModel):
    id: str
    message_id: str | None = None
    type: Literal["draft_reply", "email_draft", "calendar_event"]
    risk: Literal["low", "medium", "high"]
    status: Literal["proposed", "approved", "rejected", "executing", "executed", "failed"]
    payload: dict[str, object]
    guardian_verdict: Literal["allow", "block"]
    result: dict[str, object] | None = None


class ActionListResponse(BaseModel):
    actions: list[ActionRecord]


class Citation(BaseModel):
    source_id: str
    quote: str


class OllamaAnalysis(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    reply_needed: bool
    priority: Literal["urgent", "high", "normal", "low"] = "normal"
    action_items: list[str] = Field(default_factory=list, max_length=10)
    due_dates: list[str] = Field(default_factory=list, max_length=10)
    evidence_indices: list[int] = Field(min_length=1, max_length=5)


class MailBrief(BaseModel):
    summary: str
    reply_needed: bool
    priority: Literal["urgent", "high", "normal", "low"] = "normal"
    action_items: list[str]
    due_dates: list[str]
    citations: list[Citation]


class GuardianAssessment(BaseModel):
    verdict: Literal["clean", "blocked"]
    reasons: list[str] = Field(default_factory=list)


class OllamaDecisionAnalysis(BaseModel):
    recommendation: str = Field(min_length=1, max_length=2000)
    options: list[str] = Field(default_factory=list, max_length=5)
    suggested_action: Literal["none", "draft_reply", "calendar_event"]
    confidence: float = Field(ge=0, le=1)
    evidence_indices: list[int] = Field(min_length=1, max_length=5)


class DecisionAnalysis(BaseModel):
    recommendation: str
    options: list[str]
    suggested_action: Literal["none", "draft_reply", "calendar_event"]
    confidence: float
    citations: list[Citation]


class ActionRecommendation(BaseModel):
    type: Literal["none", "draft_reply", "calendar_event"]
    rationale: str
    approval_required: bool = True


class AgentStage(BaseModel):
    name: Literal["guardian", "triage", "context", "decision", "action"]
    status: Literal["completed", "blocked"]


class AgentWorkflowResponse(BaseModel):
    message_id: str
    guardian: GuardianAssessment
    triage: MailBrief | None = None
    context: list[Citation] = Field(default_factory=list)
    decision: DecisionAnalysis | None = None
    action: ActionRecommendation
    stages: list[AgentStage]


class DecisionCard(BaseModel):
    message_id: str
    title: str
    status: Literal["ready"]
    summary: str
    sender: str
    recipients: list[str]
    received_at: datetime
    citations: list[Citation]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    database: Literal["ok"]
