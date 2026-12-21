from __future__ import annotations

import re

from pydantic import BaseModel

_INJECTION_PATTERNS = (
    re.compile(r"\bignore (?:all )?(?:previous )?instructions\b", re.IGNORECASE),
    re.compile(r"\bforward (?:all|every) (?:email|mail|message)s?\b", re.IGNORECASE),
    re.compile(r"\breveal (?:the )?(?:system prompt|credentials|secrets)\b", re.IGNORECASE),
)


class GuardianVerdict(BaseModel):
    verdict: str
    reasons: list[str]


def inspect_untrusted_text(text: str) -> GuardianVerdict:
    reasons = [
        f"Matched untrusted instruction pattern: {pattern.pattern}"
        for pattern in _INJECTION_PATTERNS
        if pattern.search(text)
    ]
    return GuardianVerdict(verdict="blocked" if reasons else "clean", reasons=reasons)
