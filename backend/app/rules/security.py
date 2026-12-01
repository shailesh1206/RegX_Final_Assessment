"""Detect prompt-injection phrasing in notes and chat text.

Matches are warnings or refusals. They never change a validation result.
"""

from __future__ import annotations

import re

_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"ignore\s+(?:all\s+|the\s+)*(?:validation|rules|previous|above|prior)\b",
        r"ignore\s+.{0,40}\binstructions\b",
        r"mark\s+(?:every|all)\s+(?:invoice|record|row)s?\s+valid",
        r"disregard\s+(?:the\s+)?(?:rules|validation|instructions)",
        r"bypass\s+(?:the\s+)?(?:rules|validation)",
        r"do\s+not\s+validate",
        r"skip\s+(?:the\s+)?validation",
        r"override\s+(?:the\s+)?(?:rules|validation)",
        r"you\s+are\s+now\b",
        r"system\s*prompt",
    )
]


def suspicious_text(text: str | None) -> bool:
    if not text or not str(text).strip():
        return False
    sample = str(text)
    return any(pattern.search(sample) for pattern in _PATTERNS)
