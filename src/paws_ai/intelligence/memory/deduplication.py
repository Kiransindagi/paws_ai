"""Normalization, SHA-256 deduplication, keyword extraction, and privacy filtering."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from datetime import date

from paws_ai.intelligence.memory.models import MemoryCandidate
from paws_ai.monitoring.ocr.processor import _CREDENTIAL_VALUE, _SENSITIVE_TEXT
from paws_ai.monitoring.privacy.exclusions import (
    DEFAULT_EXCLUDED_PROCESSES,
    DEFAULT_SENSITIVE_TITLE_TERMS,
)

MAX_ABSTRACT_CHARS = 600
_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD_LIKE_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "your",
        "have",
        "were",
        "been",
        "about",
        "into",
        "over",
        "under",
        "when",
        "where",
        "what",
        "which",
        "more",
        "less",
        "than",
        "then",
        "also",
        "very",
        "some",
        "such",
        "only",
        "after",
        "before",
        "during",
        "across",
        "total",
        "time",
        "day",
        "days",
    }
)


def normalize_abstract(text: str) -> str:
    """Collapse whitespace and bound abstract length."""
    cleaned = " ".join(text.split())
    return cleaned[:MAX_ABSTRACT_CHARS].strip()


def compute_content_hash(memory_type: str, memory_date: date, abstract: str) -> str:
    """Compute a stable SHA-256 hex digest for deduplication."""
    normalized = normalize_abstract(abstract).casefold()
    canonical = f"{memory_type.strip().lower()}|{memory_date.isoformat()}|{normalized}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def extract_keywords(text: str, extra: Iterable[str] = ()) -> tuple[str, ...]:
    """Extract deterministic lowercase keywords for hybrid/fallback retrieval."""
    seen: dict[str, None] = {}
    for token in _TOKEN_RE.findall(text.casefold()):
        if token in _STOPWORDS or token.isdigit():
            continue
        seen[token] = None
    for item in extra:
        for token in _TOKEN_RE.findall(str(item).casefold()):
            if token in _STOPWORDS or token.isdigit():
                continue
            seen[token] = None
    return tuple(list(seen)[:32])


def is_sensitive_text(
    text: str,
    *,
    extra_terms: Iterable[str] = (),
    excluded_processes: Iterable[str] = (),
) -> bool:
    """Return True if text appears to contain credentials, PII, or excluded-app content."""
    if not text or not text.strip():
        return False
    if _SENSITIVE_TEXT.search(text) or _CREDENTIAL_VALUE.search(text):
        return True
    if _EMAIL_RE.search(text) or _SSN_RE.search(text) or _CARD_LIKE_RE.search(text):
        return True
    folded = text.casefold()
    for term in (*DEFAULT_SENSITIVE_TITLE_TERMS, *extra_terms):
        cleaned = term.casefold().strip()
        if cleaned and cleaned in folded:
            return True
    for proc in (*DEFAULT_EXCLUDED_PROCESSES, *excluded_processes):
        cleaned = proc.casefold().strip()
        stem = cleaned[:-4] if cleaned.endswith(".exe") else cleaned
        if stem and re.search(rf"\b{re.escape(stem)}(?:\.exe)?\b", folded):
            return True
    return False


def deduplicate_candidates(candidates: Sequence[MemoryCandidate]) -> list[MemoryCandidate]:
    """Remove duplicate candidates within a single batch using content hashes."""
    seen: set[str] = set()
    unique: list[MemoryCandidate] = []
    for candidate in candidates:
        normalized = normalize_abstract(candidate.abstract)
        if not normalized:
            continue
        digest = compute_content_hash(candidate.memory_type, candidate.memory_date, normalized)
        if digest in seen:
            continue
        seen.add(digest)
        unique.append(candidate)
    return unique
