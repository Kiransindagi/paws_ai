"""Authoritative activity category taxonomy shared across PAWS AI.

Defines canonical categories, productivity buckets, legacy/LLM alias mapping,
normalization helpers, and human-readable display labels so monitoring,
classification, analytics, summaries, and the dashboard agree on every label.
"""

from __future__ import annotations

from enum import StrEnum


class ActivityCategory(StrEnum):
    CODING = "coding"
    LEARNING = "learning"
    DATA_SCIENCE = "data_science"
    RESEARCH = "research"
    JOB_SEARCH = "job_search"
    COMMUNICATION = "communication"
    ENTERTAINMENT = "entertainment"
    ADMINISTRATION = "administration"
    OTHER = "other"
    UNKNOWN = "unknown"


PRODUCTIVE_CATEGORIES: frozenset[ActivityCategory] = frozenset(
    {
        ActivityCategory.CODING,
        ActivityCategory.LEARNING,
        ActivityCategory.DATA_SCIENCE,
        ActivityCategory.RESEARCH,
        ActivityCategory.JOB_SEARCH,
    }
)

UNPRODUCTIVE_CATEGORIES: frozenset[ActivityCategory] = frozenset(
    {
        ActivityCategory.ENTERTAINMENT,
    }
)

NEUTRAL_CATEGORIES: frozenset[ActivityCategory] = frozenset(
    {
        ActivityCategory.COMMUNICATION,
        ActivityCategory.ADMINISTRATION,
        ActivityCategory.OTHER,
        ActivityCategory.UNKNOWN,
    }
)

# Maps legacy stored/analytics categories and common LLM synonyms to canonical enums.
CATEGORY_ALIASES: dict[str, ActivityCategory] = {
    # Coding
    "code": ActivityCategory.CODING,
    "code_editor": ActivityCategory.CODING,
    "programming": ActivityCategory.CODING,
    "software_development": ActivityCategory.CODING,
    "development": ActivityCategory.CODING,
    "debugging": ActivityCategory.CODING,
    "ide": ActivityCategory.CODING,
    "coding_and_development": ActivityCategory.CODING,
    # Learning
    "study": ActivityCategory.LEARNING,
    "studying": ActivityCategory.LEARNING,
    "tutorial": ActivityCategory.LEARNING,
    "education": ActivityCategory.LEARNING,
    "course": ActivityCategory.LEARNING,
    # Data science
    "analysis": ActivityCategory.DATA_SCIENCE,
    "analytics": ActivityCategory.DATA_SCIENCE,
    "machine_learning": ActivityCategory.DATA_SCIENCE,
    "ml": ActivityCategory.DATA_SCIENCE,
    "jupyter": ActivityCategory.DATA_SCIENCE,
    "notebook": ActivityCategory.DATA_SCIENCE,
    # Research
    "writing": ActivityCategory.RESEARCH,
    "documentation": ActivityCategory.RESEARCH,
    "docs": ActivityCategory.RESEARCH,
    "creative": ActivityCategory.RESEARCH,
    "design": ActivityCategory.RESEARCH,
    # Job search
    "job_application": ActivityCategory.JOB_SEARCH,
    "career": ActivityCategory.JOB_SEARCH,
    "recruiting": ActivityCategory.JOB_SEARCH,
    "resume": ActivityCategory.JOB_SEARCH,
    # Communication
    "chat": ActivityCategory.COMMUNICATION,
    "email": ActivityCategory.COMMUNICATION,
    "messaging": ActivityCategory.COMMUNICATION,
    "meeting": ActivityCategory.COMMUNICATION,
    "video_call": ActivityCategory.COMMUNICATION,
    "social": ActivityCategory.COMMUNICATION,
    # Entertainment
    "video": ActivityCategory.ENTERTAINMENT,
    "gaming": ActivityCategory.ENTERTAINMENT,
    "streaming": ActivityCategory.ENTERTAINMENT,
    "music": ActivityCategory.ENTERTAINMENT,
    "browsing": ActivityCategory.ENTERTAINMENT,
    "web_browsing": ActivityCategory.ENTERTAINMENT,
    "leisure": ActivityCategory.ENTERTAINMENT,
    # Administration
    "administrative": ActivityCategory.ADMINISTRATION,
    "admin": ActivityCategory.ADMINISTRATION,
    "data_entry": ActivityCategory.ADMINISTRATION,
    "file_management": ActivityCategory.ADMINISTRATION,
    "settings": ActivityCategory.ADMINISTRATION,
    "system": ActivityCategory.ADMINISTRATION,
    # Other
    "reading": ActivityCategory.OTHER,
    "general": ActivityCategory.OTHER,
    "misc": ActivityCategory.OTHER,
    # Unknown
    "unclassified": ActivityCategory.UNKNOWN,
    "none": ActivityCategory.UNKNOWN,
    "unclear": ActivityCategory.UNKNOWN,
    "": ActivityCategory.UNKNOWN,
}

CATEGORY_LABELS: dict[str, str] = {
    ActivityCategory.CODING.value: "Coding",
    ActivityCategory.LEARNING.value: "Learning",
    ActivityCategory.DATA_SCIENCE.value: "Data Science",
    ActivityCategory.RESEARCH.value: "Research",
    ActivityCategory.JOB_SEARCH.value: "Job Search",
    ActivityCategory.COMMUNICATION.value: "Communication",
    ActivityCategory.ENTERTAINMENT.value: "Entertainment",
    ActivityCategory.ADMINISTRATION.value: "Administration",
    ActivityCategory.OTHER.value: "Other",
    ActivityCategory.UNKNOWN.value: "Unknown",
}


def _normalize_key(raw: str) -> str:
    return raw.strip().casefold().replace("-", "_").replace(" ", "_")


def parse_model_category(raw: str) -> ActivityCategory:
    """Parse a model-supplied activity string into a canonical ``ActivityCategory``.

    Raises ``ValueError`` for genuinely unsupported values.
    """
    normalized = _normalize_key(raw)
    try:
        return ActivityCategory(normalized)
    except ValueError:
        pass
    alias = CATEGORY_ALIASES.get(normalized)
    if alias is not None:
        return alias
    raise ValueError(f"Unsupported activity category: {raw!r}")


def normalize_stored_category(raw: str) -> str:
    """Normalize known legacy/alias category names to their canonical value.

    Unrecognized custom category strings are preserved (trimmed & lowercased) so
    no stored duration is ever silently discarded.
    """
    normalized = _normalize_key(raw)
    try:
        return ActivityCategory(normalized).value
    except ValueError:
        pass
    alias = CATEGORY_ALIASES.get(normalized)
    if alias is not None:
        return alias.value
    return raw.strip().casefold()


def classify_productivity(category: str) -> str:
    """Classify a category string as ``productive``, ``unproductive``, or ``neutral``."""
    try:
        resolved = parse_model_category(category)
    except ValueError:
        return "neutral"
    if resolved in PRODUCTIVE_CATEGORIES:
        return "productive"
    if resolved in UNPRODUCTIVE_CATEGORIES:
        return "unproductive"
    return "neutral"


def category_label(category: str) -> str:
    """Return a human-readable display label for a category."""
    normalized = normalize_stored_category(category)
    if normalized in CATEGORY_LABELS:
        return CATEGORY_LABELS[normalized]
    return normalized.replace("_", " ").strip().title() or "Unknown"
