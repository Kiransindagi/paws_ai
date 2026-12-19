from __future__ import annotations

from collections import deque
from dataclasses import replace
from datetime import datetime, timedelta
from paws_ai.intelligence.models import (
    ActivityCategory,
    ActivityClassification,
    ClassifiedObservation,
    ProductivityInsights,
    ProductivitySignal,
)
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.pet_events import PetEvent, PetEventType

_PRODUCTIVE_CATEGORIES = {
    ActivityCategory.CODING,
    ActivityCategory.LEARNING,
    ActivityCategory.DATA_SCIENCE,
    ActivityCategory.RESEARCH,
    ActivityCategory.JOB_SEARCH,
}


class ProductivityAnalyzer:
    """Produce conservative, in-memory signals from classified observations."""

    def __init__(
        self,
        confidence_threshold: float = 0.7,
        max_observations: int = 720,
        minimum_session_observations: int = 3,
    ) -> None:
        if not 0.0 <= confidence_threshold <= 1.0:
            raise ValueError("Confidence threshold must be between zero and one.")
        if max_observations <= 0 or minimum_session_observations <= 0:
            raise ValueError("Observation limits must be positive.")
        self._confidence_threshold = confidence_threshold
        self._samples: deque[ClassifiedObservation] = deque(
            maxlen=max_observations
        )
        self._minimum_session_observations = minimum_session_observations
        self._focus_category: ActivityCategory | None = None
        self._focus_started_at: datetime | None = None
        self._focus_last_at: datetime | None = None
        self._focus_observation_count = 0
        self._focus_active = False
        self._long_focus_reported = False
        self._break_reported = False
        self._inactive = False
        self._productive_session_count = 0

    def observe(
        self,
        observation: ActivityObservation,
        classification: ActivityClassification,
    ) -> tuple[ProductivityInsights, tuple[PetEvent, ...]]:
        summary_observation = replace(
            observation,
            process_name="",
            window_title="",
            ocr_text=None,
            screen_changed=False,
            ocr_suppressed_sensitive=False,
        )
        summary_classification = ActivityClassification(
            classification.category,
            classification.confidence,
            "In-memory activity category.",
            source=classification.source,
        )
        sample = ClassifiedObservation(summary_observation, summary_classification)
        self._samples.append(sample)
        events: list[PetEvent] = []
        is_productive = (
            not observation.is_idle
            and classification.confidence >= self._confidence_threshold
            and classification.category in _PRODUCTIVE_CATEGORIES
        )

        if is_productive:
            category_changed = (
                self._focus_category is not None
                and self._focus_category is not classification.category
            )
            gap = (
                None
                if self._focus_last_at is None
                else (observation.observed_at - self._focus_last_at).total_seconds()
            )
            if (
                self._focus_started_at is None
                or category_changed
                or gap is None
                or gap > 120
            ):
                if self._focus_active:
                    events.append(PetEvent(PetEventType.PRODUCTIVITY_SESSION_COMPLETED))
                self._start_focus(observation, classification.category)
            else:
                self._focus_observation_count += 1
                self._focus_last_at = observation.observed_at

            if (
                not self._focus_active
                and self._focus_observation_count >= self._minimum_session_observations
            ):
                self._focus_active = True
                self._productive_session_count += 1
                events.append(PetEvent(PetEventType.PRODUCTIVITY_SESSION_STARTED))

            focus_seconds = self._focus_duration(observation.observed_at)
            if self._focus_active and focus_seconds >= 25 * 60 and not self._long_focus_reported:
                self._long_focus_reported = True
                events.append(PetEvent(PetEventType.LONG_WORKING_SESSION))
            if self._focus_active and focus_seconds >= 50 * 60 and not self._break_reported:
                self._break_reported = True
                events.append(PetEvent(PetEventType.BREAK_SUGGESTED))
        else:
            if self._focus_active:
                events.append(PetEvent(PetEventType.PRODUCTIVITY_SESSION_COMPLETED))
            self._clear_focus()

        if observation.is_idle and observation.duration_seconds >= 120:
            if not self._inactive:
                events.append(PetEvent(PetEventType.USER_INACTIVE))
            self._inactive = True
        else:
            self._inactive = False

        return self._build_insights(observation.observed_at), tuple(events)

    def prune(
        self,
        now: datetime,
        max_age: timedelta = timedelta(hours=1),
    ) -> None:
        while self._samples and now - self._samples[0].observation.observed_at > max_age:
            self._samples.popleft()

    def signal_for(
        self,
        observation: ActivityObservation,
        classification: ActivityClassification,
    ) -> ProductivitySignal:
        if observation.is_idle:
            return ProductivitySignal.INACTIVE
        if (
            classification.confidence < self._confidence_threshold
            or classification.category is ActivityCategory.UNKNOWN
        ):
            return ProductivitySignal.UNKNOWN
        if classification.category in _PRODUCTIVE_CATEGORIES:
            return ProductivitySignal.PRODUCTIVE
        if classification.category is ActivityCategory.ENTERTAINMENT:
            return ProductivitySignal.POTENTIAL_DISTRACTION
        return ProductivitySignal.NEUTRAL

    def _start_focus(
        self,
        observation: ActivityObservation,
        category: ActivityCategory,
    ) -> None:
        self._focus_category = category
        self._focus_started_at = observation.observed_at
        self._focus_last_at = observation.observed_at
        self._focus_observation_count = 1
        self._focus_active = False
        self._long_focus_reported = False
        self._break_reported = False

    def _clear_focus(self) -> None:
        self._focus_category = None
        self._focus_started_at = None
        self._focus_last_at = None
        self._focus_observation_count = 0
        self._focus_active = False
        self._long_focus_reported = False
        self._break_reported = False

    def _focus_duration(self, now: datetime) -> float:
        if self._focus_started_at is None:
            return 0.0
        return max(0.0, (now - self._focus_started_at).total_seconds())

    def _build_insights(self, now: datetime) -> ProductivityInsights:
        durations: dict[str, float] = {}
        total_active_seconds = 0.0
        inactive_seconds = 0.0
        unknown_seconds = 0.0
        switches = 0
        previous_application: str | None = None
        recent_switches = 0
        recent_samples: list[ClassifiedObservation] = []

        for sample in self._samples:
            observation = sample.observation
            classification = sample.classification
            if observation.is_idle:
                inactive_seconds += observation.duration_seconds
            else:
                total_active_seconds += observation.duration_seconds
                if (
                    classification.confidence >= self._confidence_threshold
                    and classification.category is not ActivityCategory.UNKNOWN
                ):
                    category = classification.category.value
                    durations[category] = (
                        durations.get(category, 0.0)
                        + observation.duration_seconds
                    )
                else:
                    unknown_seconds += observation.duration_seconds

            app = observation.application.casefold()
            if previous_application is not None and app != previous_application:
                switches += 1
            previous_application = app
            recent_samples.append(sample)
            if len(recent_samples) > 10:
                recent_samples.pop(0)

        if len(recent_samples) > 1:
            recent_switches = sum(
                left.observation.application.casefold()
                != right.observation.application.casefold()
                for left, right in zip(recent_samples, recent_samples[1:])
            )

        distraction_seconds = self._qualified_distraction_seconds()
        return ProductivityInsights(
            generated_at=now,
            category_durations_seconds=durations,
            total_active_seconds=total_active_seconds,
            productive_session_count=self._productive_session_count,
            current_focus_seconds=(
                self._focus_duration(now) if self._focus_active else 0.0
            ),
            application_switch_count=switches,
            frequent_application_switching=(
                len(recent_samples) >= 5 and recent_switches >= 4
            ),
            potential_distraction_seconds=distraction_seconds,
            inactive_seconds=inactive_seconds,
            unknown_seconds=unknown_seconds,
        )

    def _qualified_distraction_seconds(self) -> float:
        samples = list(self._samples)
        total = 0.0
        index = 0
        while index < len(samples):
            sample = samples[index]
            if self.signal_for(sample.observation, sample.classification) is not (
                ProductivitySignal.POTENTIAL_DISTRACTION
            ):
                index += 1
                continue
            segment: list[ClassifiedObservation] = [sample]
            next_index = index + 1
            while next_index < len(samples):
                candidate = samples[next_index]
                gap = (
                    candidate.observation.observed_at
                    - segment[-1].observation.observed_at
                ).total_seconds()
                if (
                    gap > 120
                    or self.signal_for(
                        candidate.observation,
                        candidate.classification,
                    )
                    is not ProductivitySignal.POTENTIAL_DISTRACTION
                ):
                    break
                segment.append(candidate)
                next_index += 1
            duration = sum(item.observation.duration_seconds for item in segment)
            if len(segment) >= 3 and duration >= 120:
                total += duration
            index = max(next_index, index + 1)
        return total
