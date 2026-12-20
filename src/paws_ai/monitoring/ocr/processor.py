import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping
from numbers import Real
from typing import Protocol

import cv2
import numpy as np

from paws_ai.monitoring.models import CapturedFrame, OCRResult

logger = logging.getLogger(__name__)

_SENSITIVE_TEXT = re.compile(
    r"\b(password|passcode|passphrase|pin|one[- ]time password|otp|verification code|"
    r"authentication code|security key|recovery code|private key|secret key|"
    r"client secret|api key|access token)\b",
    re.IGNORECASE,
)
_CREDENTIAL_VALUE = re.compile(
    r"\b(?:eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    r"|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,})\b"
)


class OCRRecognizer(Protocol):
    def recognize(self, frame: CapturedFrame) -> tuple[list[str], list[float]]: ...

    def close(self) -> None: ...


class _PaddlePipeline(Protocol):
    def predict(self, input: np.ndarray) -> Iterable[object]: ...


class PaddleOCRRecognizer:
    """Run PaddleOCR's CPU inference pipeline lazily, only after opt-in."""

    def __init__(self) -> None:
        self._engine: _PaddlePipeline | None = None

    def recognize(self, frame: CapturedFrame) -> tuple[list[str], list[float]]:
        image = np.frombuffer(frame.bgra, dtype=np.uint8).reshape(
            (frame.height, frame.width, 4)
        )
        rgb_image = cv2.cvtColor(image, cv2.COLOR_BGRA2RGB)
        results = self._get_engine().predict(input=rgb_image)

        lines: list[str] = []
        scores: list[float] = []
        for result in results:
            payload = self._result_payload(result)
            raw_lines = payload.get("rec_texts", [])
            raw_scores = payload.get("rec_scores", [])
            if isinstance(raw_lines, Iterable) and not isinstance(
                raw_lines,
                (str, bytes),
            ):
                lines.extend(
                    line.strip()
                    for line in raw_lines
                    if isinstance(line, str) and line.strip()
                )
            if isinstance(raw_scores, Iterable) and not isinstance(
                raw_scores,
                (str, bytes),
            ):
                scores.extend(
                    min(1.0, max(0.0, float(score)))
                    for score in raw_scores
                    if isinstance(score, Real)
                )
        return lines, scores

    def close(self) -> None:
        self._engine = None

    def _get_engine(self) -> _PaddlePipeline:
        if self._engine is None:
            try:
                from paddleocr import PaddleOCR
            except ImportError as error:
                raise RuntimeError(
                    "Local OCR dependencies are missing; install "
                    "requirements-monitoring.txt."
                ) from error
            self._engine = PaddleOCR(
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=False,
                engine="paddle",
                enable_mkldnn=False,
            )
        return self._engine

    @staticmethod
    def _result_payload(result: object) -> Mapping[str, object]:
        mapping = PaddleOCRRecognizer._mapping(result)
        if mapping is None:
            return {}
        nested = mapping.get("res", mapping)
        return nested if isinstance(nested, Mapping) else {}

    @staticmethod
    def _mapping(value: object) -> Mapping[str, object] | None:
        if isinstance(value, Mapping):
            return value
        encoded = getattr(value, "json", None)
        if isinstance(encoded, Mapping):
            return encoded
        if isinstance(encoded, str):
            try:
                decoded = json.loads(encoded)
            except json.JSONDecodeError:
                logger.debug("PaddleOCR returned an unreadable JSON result.")
                return None
            return decoded if isinstance(decoded, Mapping) else None
        return None


class OCRProcessor:
    def __init__(self, recognizer: OCRRecognizer) -> None:
        self._recognizer = recognizer

    def process(self, frame: CapturedFrame) -> OCRResult:
        return self.process_cancellable(frame, cancelled=None)

    def process_cancellable(
        self,
        frame: CapturedFrame,
        cancelled: Callable[[], bool] | None = None,
    ) -> OCRResult:
        cancellable = getattr(type(self._recognizer), "recognize_cancellable", None)
        if callable(cancellable):
            lines, scores = self._recognizer.recognize_cancellable(
                frame,
                cancelled=cancelled,
            )
        else:
            lines, scores = self._recognizer.recognize(frame)
        text = "\n".join(lines).strip()
        if _SENSITIVE_TEXT.search(text) or _CREDENTIAL_VALUE.search(text):
            return OCRResult(
                text=None,
                confidence=0.0,
                suppressed_sensitive_content=True,
            )
        confidence = sum(scores) / len(scores) if scores else 0.0
        return OCRResult(
            text=text or None,
            confidence=min(1.0, max(0.0, confidence)),
        )

    def start(self) -> None:
        starter = getattr(type(self._recognizer), "start", None)
        if callable(starter):
            self._recognizer.start()

    def health_snapshot(self) -> object | None:
        snapshot = getattr(type(self._recognizer), "health_snapshot", None)
        if callable(snapshot):
            return self._recognizer.health_snapshot()
        return None

    def close(self) -> None:
        self._recognizer.close()
