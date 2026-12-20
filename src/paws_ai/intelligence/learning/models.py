"""Deterministic Learning Intelligence & Tracker models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

LearningMode = Literal["passive", "active", "applied", "research"]


@dataclass(frozen=True)
class LearningEntry:
    """Privacy-safe chronological learning observation (never contains raw OCR)."""

    time_str: str
    application: str
    category: str
    learning_mode: LearningMode
    topic: str | None
    duration_seconds: float
    secondary_category: str = ""
    confidence: float = 0.0
    source: str = "rules"


@dataclass(frozen=True)
class LearningReport:
    """Deterministic daily learning breakdown and weekly consistency metrics."""

    summary_date: date
    total_learning_seconds: float = 0.0
    passive_seconds: float = 0.0
    active_seconds: float = 0.0
    applied_seconds: float = 0.0
    research_seconds: float = 0.0
    learning_to_implementation_ratio: float | None = None
    subject_durations: dict[str, float] = field(default_factory=dict)
    subject_switches: int = 0
    daily_active_days_last_7: int = 0
    weekly_consistency_ratio: float = 0.0
    timeline: list[LearningEntry] = field(default_factory=list)
    has_data: bool = False
