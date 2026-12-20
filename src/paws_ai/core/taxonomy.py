"""Authoritative activity category taxonomy shared across PAWS AI.

Defines canonical categories, productivity buckets, legacy/LLM alias mapping,
normalization helpers, and human-readable display labels so monitoring,
classification, analytics, learning tracking, summaries, and the dashboard
agree on every label.
"""

from __future__ import annotations

from enum import StrEnum


class ActivityCategory(StrEnum):
    CODING = "coding"
    DEBUGGING = "debugging"
    LEARNING = "learning"
    RESEARCH = "research"
    READING = "reading"
    WRITING = "writing"
    DATA_ANALYSIS = "data_analysis"
    DATA_SCIENCE = "data_science"  # Preserved for backward compatibility
    JOB_SEARCH = "job_search"  # Preserved for backward compatibility
    COMMUNICATION = "communication"
    ADMINISTRATION = "administration"
    BROWSING = "browsing"
    ENTERTAINMENT = "entertainment"
    SOCIAL_MEDIA = "social_media"
    DESIGN = "design"
    MEETINGS = "meetings"
    IDLE = "idle"
    OTHER = "other"  # Preserved for backward compatibility
    UNKNOWN = "unknown"


PRODUCTIVE_CATEGORIES: frozenset[ActivityCategory] = frozenset(
    {
        ActivityCategory.CODING,
        ActivityCategory.DEBUGGING,
        ActivityCategory.LEARNING,
        ActivityCategory.RESEARCH,
        ActivityCategory.READING,
        ActivityCategory.WRITING,
        ActivityCategory.DATA_ANALYSIS,
        ActivityCategory.DATA_SCIENCE,
        ActivityCategory.DESIGN,
        ActivityCategory.JOB_SEARCH,
    }
)

UNPRODUCTIVE_CATEGORIES: frozenset[ActivityCategory] = frozenset(
    {
        ActivityCategory.ENTERTAINMENT,
        ActivityCategory.SOCIAL_MEDIA,
    }
)

NEUTRAL_CATEGORIES: frozenset[ActivityCategory] = frozenset(
    {
        ActivityCategory.COMMUNICATION,
        ActivityCategory.ADMINISTRATION,
        ActivityCategory.BROWSING,
        ActivityCategory.MEETINGS,
        ActivityCategory.IDLE,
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
    "ide": ActivityCategory.CODING,
    "coding_and_development": ActivityCategory.CODING,
    "terminal_development": ActivityCategory.CODING,
    # Debugging
    "debug": ActivityCategory.DEBUGGING,
    "troubleshooting": ActivityCategory.DEBUGGING,
    "testing": ActivityCategory.DEBUGGING,
    "bug_fixing": ActivityCategory.DEBUGGING,
    "error_investigation": ActivityCategory.DEBUGGING,
    # Learning
    "study": ActivityCategory.LEARNING,
    "studying": ActivityCategory.LEARNING,
    "tutorial": ActivityCategory.LEARNING,
    "education": ActivityCategory.LEARNING,
    "educational_video": ActivityCategory.LEARNING,
    "course": ActivityCategory.LEARNING,
    "ai_assisted_learning": ActivityCategory.LEARNING,
    # Research
    "paper": ActivityCategory.RESEARCH,
    "academic_research": ActivityCategory.RESEARCH,
    "technical_research": ActivityCategory.RESEARCH,
    "documentation": ActivityCategory.RESEARCH,
    "docs": ActivityCategory.RESEARCH,
    # Reading
    "article": ActivityCategory.READING,
    "book": ActivityCategory.READING,
    "ebook": ActivityCategory.READING,
    # Writing
    "notes": ActivityCategory.WRITING,
    "note_taking": ActivityCategory.WRITING,
    "authoring": ActivityCategory.WRITING,
    "creative_writing": ActivityCategory.WRITING,
    "report": ActivityCategory.WRITING,
    # Data analysis / legacy data_science
    "analysis": ActivityCategory.DATA_ANALYSIS,
    "analytics": ActivityCategory.DATA_ANALYSIS,
    "data_analytics": ActivityCategory.DATA_ANALYSIS,
    "spreadsheet_analysis": ActivityCategory.DATA_ANALYSIS,
    "machine_learning": ActivityCategory.DATA_SCIENCE,
    "ml": ActivityCategory.DATA_SCIENCE,
    "jupyter": ActivityCategory.DATA_ANALYSIS,
    "notebook": ActivityCategory.DATA_ANALYSIS,
    # Design
    "creative": ActivityCategory.DESIGN,
    "ui_design": ActivityCategory.DESIGN,
    "ux_design": ActivityCategory.DESIGN,
    "graphic_design": ActivityCategory.DESIGN,
    "prototyping": ActivityCategory.DESIGN,
    # Job search
    "job_application": ActivityCategory.JOB_SEARCH,
    "career": ActivityCategory.JOB_SEARCH,
    "recruiting": ActivityCategory.JOB_SEARCH,
    "resume": ActivityCategory.JOB_SEARCH,
    # Meetings
    "meeting": ActivityCategory.MEETINGS,
    "video_call": ActivityCategory.MEETINGS,
    "call": ActivityCategory.MEETINGS,
    "standup": ActivityCategory.MEETINGS,
    "huddle": ActivityCategory.MEETINGS,
    # Communication
    "chat": ActivityCategory.COMMUNICATION,
    "email": ActivityCategory.COMMUNICATION,
    "messaging": ActivityCategory.COMMUNICATION,
    # Social media
    "social": ActivityCategory.SOCIAL_MEDIA,
    "social_network": ActivityCategory.SOCIAL_MEDIA,
    # Browsing
    "web_browsing": ActivityCategory.BROWSING,
    "web": ActivityCategory.BROWSING,
    "surfing": ActivityCategory.BROWSING,
    # Entertainment
    "video": ActivityCategory.ENTERTAINMENT,
    "gaming": ActivityCategory.ENTERTAINMENT,
    "streaming": ActivityCategory.ENTERTAINMENT,
    "music": ActivityCategory.ENTERTAINMENT,
    "leisure": ActivityCategory.ENTERTAINMENT,
    # Administration
    "administrative": ActivityCategory.ADMINISTRATION,
    "admin": ActivityCategory.ADMINISTRATION,
    "data_entry": ActivityCategory.ADMINISTRATION,
    "file_management": ActivityCategory.ADMINISTRATION,
    "settings": ActivityCategory.ADMINISTRATION,
    "system": ActivityCategory.ADMINISTRATION,
    # Idle
    "inactive": ActivityCategory.IDLE,
    "away": ActivityCategory.IDLE,
    # Other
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
    ActivityCategory.DEBUGGING.value: "Debugging",
    ActivityCategory.LEARNING.value: "Learning",
    ActivityCategory.RESEARCH.value: "Research",
    ActivityCategory.READING.value: "Reading",
    ActivityCategory.WRITING.value: "Writing",
    ActivityCategory.DATA_ANALYSIS.value: "Data Analysis",
    ActivityCategory.DATA_SCIENCE.value: "Data Science",
    ActivityCategory.JOB_SEARCH.value: "Job Search",
    ActivityCategory.COMMUNICATION.value: "Communication",
    ActivityCategory.ADMINISTRATION.value: "Administration",
    ActivityCategory.BROWSING.value: "Browsing",
    ActivityCategory.ENTERTAINMENT.value: "Entertainment",
    ActivityCategory.SOCIAL_MEDIA.value: "Social Media",
    ActivityCategory.DESIGN.value: "Design",
    ActivityCategory.MEETINGS.value: "Meetings",
    ActivityCategory.IDLE.value: "Idle",
    ActivityCategory.OTHER.value: "Other",
    ActivityCategory.UNKNOWN.value: "Unknown",
}

LEARNING_MODES: frozenset[str] = frozenset({"passive", "active", "applied", "research"})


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
