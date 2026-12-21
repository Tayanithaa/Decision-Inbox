from __future__ import annotations

import re

from schemas.models import EmailMessage, PriorityScore, ScoreFeatures

_DEADLINE_PATTERN = re.compile(
    r"\b(today|tomorrow|by (?:\w+day|eod|end of day)|"
    r"deadline|due (?:today|tomorrow|this week|by))\b",
    re.IGNORECASE,
)
_RESPONSE_PATTERN = re.compile(
    r"\b(please (?:reply|confirm|approve|review)|"
    r"could you|can you|let me know|need your (?:approval|decision)|"
    r"your (?:decision|approval|input)|respond by)\b",
    re.IGNORECASE,
)
_COMMITMENT_PATTERN = re.compile(
    r"\b(i will|we will|you promised|waiting for your|"
    r"following up on|as agreed)\b",
    re.IGNORECASE,
)
_AUTOMATED_PATTERN = re.compile(
    r"\b(no[- ]reply|newsletter|unsubscribe|automated notification)\b",
    re.IGNORECASE,
)


def priority_score(email: EmailMessage) -> PriorityScore:
    text = f"{email.subject}\n{email.body_text}"
    features = ScoreFeatures(
        needs_response=bool(_RESPONSE_PATTERN.search(text)),
        has_deadline=bool(_DEADLINE_PATTERN.search(text)),
        sender_not_automated=not bool(_AUTOMATED_PATTERN.search(email.sender)),
        has_commitment_language=bool(_COMMITMENT_PATTERN.search(text)),
        is_automated=bool(_AUTOMATED_PATTERN.search(f"{email.sender} {text}")),
    )

    score = 0.18
    score += 0.30 if features.needs_response else 0
    score += 0.25 if features.has_deadline else 0
    score += 0.12 if features.has_commitment_language else 0
    score += 0.10 if features.sender_not_automated else 0
    score -= 0.45 if features.is_automated else 0
    bounded_score = round(max(0.0, min(1.0, score)), 3)

    reasons: list[str] = []
    if features.needs_response:
        reasons.append("asks for a response or decision")
    if features.has_deadline:
        reasons.append("mentions a deadline")
    if features.has_commitment_language:
        reasons.append("contains commitment or follow-up language")
    if features.is_automated:
        reasons.append("appears automated")
    reason = "; ".join(reasons) or "No explicit decision or deadline detected"

    return PriorityScore(score=bounded_score, features=features, reason=reason)
