"""Deterministic learning mode classification and tracker.

Computes passive, active, applied, and research learning durations strictly from
verified activity observations and persisted daily summaries. Never infers
learning from bare executable names alone and never claims topic mastery.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta

from paws_ai.core.taxonomy import category_label, normalize_stored_category
from paws_ai.intelligence.learning.models import LearningEntry, LearningMode, LearningReport
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore

_PASSIVE_SECONDARY = frozenset({"educational_video", "course", "lecture", "tutorial"})
_ACTIVE_SECONDARY = frozenset(
    {
        "ai_assisted_learning",
        "ai_assisted_debugging",
        "exercise",
        "note_taking",
        "coding_practice",
    }
)
_RESEARCH_SECONDARY = frozenset({"documentation", "research_paper", "technical_reading"})


def infer_learning_mode(obs: ActivityObservation) -> LearningMode | None:
    """Return a deterministic learning mode for an observation, or None.

    Never infers learning from a bare executable name without context evidence.
    """
    if obs.is_idle:
        return None

    explicit_mode = obs.learning_mode.strip().lower()
    if explicit_mode == "passive":
        return "passive"
    if explicit_mode == "active":
        return "active"
    if explicit_mode == "applied":
        return "applied"
    if explicit_mode == "research":
        return "research"

    sec = obs.secondary_category.strip().lower()
    cat = normalize_stored_category(obs.activity_category)
    has_context_evidence = bool(obs.topic.strip() or obs.classification_evidence or sec)

    if sec in _PASSIVE_SECONDARY:
        return "passive"
    if sec in _ACTIVE_SECONDARY:
        return "active"

    if cat == "learning":
        if any(token in sec for token in ("video", "tutorial", "lecture", "course")):
            return "passive"
        if has_context_evidence:
            return "active"
        return "passive"

    if cat == "research":
        return "research"

    if cat == "reading" and sec in _RESEARCH_SECONDARY:
        return "research"

    if cat == "debugging" and has_context_evidence:
        return "active"

    if cat in {"coding", "data_analysis", "data_science"} and has_context_evidence:
        return "applied"

    return None


def compute_learning_breakdown(observations: Sequence[ActivityObservation]) -> dict[str, float]:
    """Compute a compact learning breakdown dict suitable for summary persistence."""
    passive = 0.0
    active = 0.0
    applied = 0.0
    research = 0.0
    for obs in observations:
        dur = max(0.0, float(obs.duration_seconds))
        if dur <= 0.0:
            continue
        mode = infer_learning_mode(obs)
        if mode == "passive":
            passive += dur
        elif mode == "active":
            active += dur
        elif mode == "applied":
            applied += dur
        elif mode == "research":
            research += dur
    total = passive + active + applied + research
    return {
        "passive_seconds": round(passive, 1),
        "active_seconds": round(active, 1),
        "applied_seconds": round(applied, 1),
        "research_seconds": round(research, 1),
        "total_learning_seconds": round(total, 1),
    }


def _compute_ratio(passive: float, active: float, applied: float) -> float | None:
    if passive <= 0.0:
        return None
    practice = active + applied
    if practice <= 0.0:
        return 0.0
    return round(practice / passive, 2)


def _as_non_negative_float(value: object) -> float:
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    if isinstance(value, str):
        try:
            return max(0.0, float(value))
        except ValueError:
            return 0.0
    return 0.0


class LearningTracker:
    """Computes deterministic learning reports from stored observations and summaries."""

    def __init__(self, store: ActivityStore) -> None:
        self._store = store

    def daily_report(self, day: date, *, include_weekly: bool = True) -> LearningReport:
        """Build a learning report for ``day`` without inventing data or mastery."""
        observations = self._store.observations_for_date(day)
        if observations:
            report = self._from_observations(day, observations)
        else:
            report = self._from_summary(day)

        if not include_weekly:
            return report

        active_days = 0
        for offset in range(6, -1, -1):
            candidate = day - timedelta(days=offset)
            if candidate == day:
                if report.has_data:
                    active_days += 1
            elif self.daily_report(candidate, include_weekly=False).has_data:
                active_days += 1

        return LearningReport(
            summary_date=report.summary_date,
            total_learning_seconds=report.total_learning_seconds,
            passive_seconds=report.passive_seconds,
            active_seconds=report.active_seconds,
            applied_seconds=report.applied_seconds,
            research_seconds=report.research_seconds,
            learning_to_implementation_ratio=report.learning_to_implementation_ratio,
            subject_durations=report.subject_durations,
            subject_switches=report.subject_switches,
            daily_active_days_last_7=active_days,
            weekly_consistency_ratio=round(active_days / 7.0, 2),
            timeline=report.timeline,
            has_data=report.has_data,
        )

    def weekly_consistency(self, end_day: date, days: int = 7) -> tuple[int, float]:
        """Return ``(active_learning_days, consistency_ratio)`` ending at ``end_day``."""
        window = max(1, days)
        active = 0
        for offset in range(window - 1, -1, -1):
            if self.daily_report(end_day - timedelta(days=offset), include_weekly=False).has_data:
                active += 1
        return active, round(active / float(window), 2)

    def _from_observations(
        self, day: date, observations: Sequence[ActivityObservation]
    ) -> LearningReport:
        passive = 0.0
        active = 0.0
        applied = 0.0
        research = 0.0
        subjects: defaultdict[str, float] = defaultdict(float)
        timeline: list[LearningEntry] = []
        last_subject: str | None = None
        subject_switches = 0

        for obs in observations:
            dur = max(0.0, float(obs.duration_seconds))
            if dur <= 0.0:
                continue
            mode = infer_learning_mode(obs)
            if mode is None:
                continue

            if mode == "passive":
                passive += dur
            elif mode == "active":
                active += dur
            elif mode == "applied":
                applied += dur
            else:
                research += dur

            cat = normalize_stored_category(obs.activity_category)
            topic = obs.topic.strip() or None
            subject = topic if topic is not None else category_label(cat)
            subjects[subject] += dur
            if last_subject is not None and subject != last_subject:
                subject_switches += 1
            last_subject = subject

            app = obs.application.strip() or obs.process_name.strip() or "Unknown app"
            timeline.append(
                LearningEntry(
                    time_str=obs.observed_at.astimezone().strftime("%H:%M"),
                    application=app,
                    category=cat,
                    learning_mode=mode,
                    topic=topic,
                    duration_seconds=dur,
                    secondary_category=obs.secondary_category.strip(),
                    confidence=max(0.0, min(1.0, float(obs.confidence))),
                    source=obs.classification_source.strip() or "rules",
                )
            )

        total = passive + active + applied + research
        sorted_subjects = dict(sorted(subjects.items(), key=lambda item: -item[1]))
        return LearningReport(
            summary_date=day,
            total_learning_seconds=total,
            passive_seconds=passive,
            active_seconds=active,
            applied_seconds=applied,
            research_seconds=research,
            learning_to_implementation_ratio=_compute_ratio(passive, active, applied),
            subject_durations=sorted_subjects,
            subject_switches=subject_switches,
            timeline=timeline,
            has_data=total > 0.0,
        )

    def _from_summary(self, day: date) -> LearningReport:
        payload = self._store.get_summary(day)
        if payload is None:
            return LearningReport(summary_date=day, has_data=False)

        raw_breakdown = payload.get("learning_breakdown")
        if isinstance(raw_breakdown, dict):
            passive = _as_non_negative_float(raw_breakdown.get("passive_seconds"))
            active = _as_non_negative_float(raw_breakdown.get("active_seconds"))
            applied = _as_non_negative_float(raw_breakdown.get("applied_seconds"))
            research = _as_non_negative_float(raw_breakdown.get("research_seconds"))
            total = passive + active + applied + research
            return LearningReport(
                summary_date=day,
                total_learning_seconds=total,
                passive_seconds=passive,
                active_seconds=active,
                applied_seconds=applied,
                research_seconds=research,
                learning_to_implementation_ratio=_compute_ratio(passive, active, applied),
                has_data=total > 0.0,
            )

        raw_cats = payload.get("category_durations_seconds")
        if not isinstance(raw_cats, dict):
            return LearningReport(summary_date=day, has_data=False)

        passive = 0.0
        research = 0.0
        for raw_cat, raw_secs in raw_cats.items():
            cat = normalize_stored_category(str(raw_cat))
            secs = _as_non_negative_float(raw_secs)
            if cat == "learning":
                passive += secs
            elif cat == "research":
                research += secs

        total = passive + research
        if total <= 0.0:
            return LearningReport(summary_date=day, has_data=False)

        return LearningReport(
            summary_date=day,
            total_learning_seconds=total,
            passive_seconds=passive,
            research_seconds=research,
            learning_to_implementation_ratio=_compute_ratio(passive, 0.0, 0.0),
            has_data=True,
        )
