import math
from dataclasses import dataclass


@dataclass(frozen=True)
class LocalAISettings:
    local_ai_enabled: bool = False
    model_name: str = "qwen3:8b"
    inference_interval_seconds: int = 60
    confidence_threshold: float = 0.7
    ocr_classification_enabled: bool = True
    activity_insights_enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.local_ai_enabled, bool):
            raise ValueError("local_ai_enabled must be a bool.")
        if not isinstance(self.ocr_classification_enabled, bool):
            raise ValueError("ocr_classification_enabled must be a bool.")
        if not isinstance(self.activity_insights_enabled, bool):
            raise ValueError("activity_insights_enabled must be a bool.")
        if not self.model_name.strip():
            raise ValueError("model_name cannot be empty.")
        if type(self.inference_interval_seconds) is not int or not (
            15 <= self.inference_interval_seconds <= 600
        ):
            raise ValueError(
                "inference_interval_seconds must be an integer from 15 to 600."
            )
        if (
            not math.isfinite(self.confidence_threshold)
            or not 0.5 <= self.confidence_threshold <= 0.95
        ):
            raise ValueError("confidence_threshold must be between 0.5 and 0.95.")
