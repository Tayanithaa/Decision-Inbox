from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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
    reason: str
    score: float
    card_status: Literal["pending", "ready", "generating", "failed"]
    guardian_verdict: Literal["clean", "suspicious", "blocked"]


class FeedResponse(BaseModel):
    items: list[FeedItem]
    next_cursor: int | None


class SyncResponse(BaseModel):
    source: Literal["demo"]
    imported: int
    ranked: int
    blocked: int


class Citation(BaseModel):
    source_id: str
    quote: str


class DecisionCard(BaseModel):
    message_id: str
    title: str
    status: Literal["ready"]
    summary: str
    citations: list[Citation]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    database: Literal["ok"]
