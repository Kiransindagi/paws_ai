from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from paws_ai.monitoring.models import ActivityObservation


class ActivityCategory(str, Enum):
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


class ClassificationSource(str, Enum):
    RULES = "rules"
    LOCAL_MODEL = "local_model"
    CONTEXT = "context"


class ProductivitySignal(str, Enum):
    PRODUCTIVE = "productive"
    NEUTRAL = "neutral"
    POTENTIAL_DISTRACTION = "potential_distraction"
    INACTIVE = "inactive"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ActivityClassification:
    category: ActivityCategory
    confidence: float
    reason: str
    evidence: tuple[str, ...] = ()
    source: ClassificationSource = ClassificationSource.RULES

    def __post_init__(self) -> None:
        if not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Classification confidence must be between zero and one.")
        if not self.reason.strip():
            raise ValueError("Classification reason cannot be empty.")


@dataclass(frozen=True)
class ClassifiedObservation:
    observation: ActivityObservation
    classification: ActivityClassification


@dataclass(frozen=True)
class ProductivityInsights:
    generated_at: datetime
    category_durations_seconds: dict[str, float]
    total_active_seconds: float
    productive_session_count: int
    current_focus_seconds: float
    application_switch_count: int
    frequent_application_switching: bool
    potential_distraction_seconds: float
    inactive_seconds: float
    unknown_seconds: float


@dataclass(frozen=True)
class FocusPeriod:
    category: ActivityCategory
    started_at: datetime
    ended_at: datetime
    duration_seconds: float
    observation_count: int
