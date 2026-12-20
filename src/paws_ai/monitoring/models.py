import math
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class WindowContext:
    application: str
    process_name: str
    window_title: str
    bounds: tuple[int, int, int, int] | None = None
    is_locked: bool = False
    process_id: int | None = None
    window_handle: int | None = None
    executable_path: str = ""
    domain: str = ""
    page_title: str = ""
    url: str = ""
    browser_context_source: str = ""


@dataclass(frozen=True)
class CapturedFrame:
    bgra: bytes
    width: int
    height: int
    left: int
    top: int


@dataclass(frozen=True)
class OCRResult:
    text: str | None
    confidence: float
    suppressed_sensitive_content: bool = False


@dataclass(frozen=True)
class ActivityObservation:
    observed_at: datetime
    application: str
    process_name: str
    window_title: str
    ocr_text: str | None
    activity_category: str = "unclassified"
    confidence: float = 0.0
    ocr_confidence: float = 0.0
    duration_seconds: float = 0.0
    is_idle: bool = False
    screen_changed: bool = False
    ocr_suppressed_sensitive: bool = False
    classification_source: str = "rules"
    classification_reason: str = ""
    classification_evidence: tuple[str, ...] = ()
    secondary_category: str = ""
    learning_mode: str = ""
    topic: str = ""
    process_id: int = 0
    domain: str = ""
    page_title: str = ""
    browser_context_source: str = ""
    activity_label: str = ""

    def __post_init__(self) -> None:
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("Activity observation timestamps must be timezone-aware.")
        if not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Activity confidence must be between zero and one.")
        if not math.isfinite(self.ocr_confidence) or not 0.0 <= self.ocr_confidence <= 1.0:
            raise ValueError("OCR confidence must be between zero and one.")
        if not math.isfinite(self.duration_seconds) or self.duration_seconds < 0.0:
            raise ValueError("Activity duration cannot be negative.")


@dataclass(frozen=True)
class MonitoringHealth:
    """Observable monitoring controller and OCR worker telemetry (no content)."""

    state: str
    enabled: bool
    observation_count: int
    ocr_worker_state: str = "stopped"
    ocr_worker_pid: int | None = None
    ocr_queue_depth: int = 0
    ocr_dropped_frames: int = 0
    ocr_timeout_count: int = 0
    ocr_crash_count: int = 0
    ocr_restart_count: int = 0
    last_capture_ms: float = 0.0
    last_ocr_ms: float = 0.0
    last_db_write_ms: float = 0.0
    last_error_category: str = "none"
