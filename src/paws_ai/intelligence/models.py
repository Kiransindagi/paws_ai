from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from paws_ai.core.taxonomy import ActivityCategory
from paws_ai.monitoring.models import ActivityObservation


class ClassificationSource(StrEnum):
    RULES = "rules"
    CONTEXT = "context"
    LOCAL_MODEL = "local_model"
    CLOUD_MODEL = "cloud_model"


class ProductivitySignal(StrEnum):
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
    secondary_category: str = ""
    learning_mode: str = ""
    topic: str = ""
    domain: str = ""
    activity_label: str = ""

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


@dataclass(frozen=True)
class InferenceStatus:
    """Observable status of AI inference (no prompt or OCR content)."""

    state: str
    reason: str
    model_name: str
    provider_available: bool
    last_skip_reason: str = ""
    last_error: str = ""
    available_memory_bytes: int | None = None
    required_memory_bytes: int | None = None
    skipped_count: int = 0
    failure_count: int = 0
    success_count: int = 0
    connection_state: str = "unknown"
    model_loaded: bool = False
    last_success_at: str = ""
    banner_message: str = ""
