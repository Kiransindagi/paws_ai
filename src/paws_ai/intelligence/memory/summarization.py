"""Privacy-safe memory abstract generation from derived daily summaries & analytics.

Never consumes raw screenshots, raw OCR text, or window titles.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from paws_ai.core.taxonomy import category_label, normalize_stored_category
from paws_ai.intelligence.analytics.engine import DailyAnalytics, format_duration
from paws_ai.intelligence.memory.deduplication import (
    extract_keywords,
    is_sensitive_text,
    normalize_abstract,
)
from paws_ai.intelligence.memory.models import MemoryCandidate, MemoryType
from paws_ai.storage.database import DailySummary

_MIN_SESSION_SECONDS = 600.0
_MIN_DISTRACTION_SECONDS = 600.0
_MIN_DISTRACTION_SCORE = 0.35
_MAX_WORK_SESSIONS = 3


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _as_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value))
        except ValueError:
            return default
    return default


def build_memories_from_daily_summary(
    summary: DailySummary,
    analytics: DailyAnalytics | None = None,
    *,
    goals: Sequence[str] = (),
    sensitive_terms: Iterable[str] = (),
    excluded_processes: Iterable[str] = (),
) -> tuple[list[MemoryCandidate], int]:
    """Generate approved, privacy-filtered memory candidates from derived aggregates.

    Returns ``(candidates, skipped_sensitive_count)``.
    """
    candidates: list[MemoryCandidate] = []
    skipped_sensitive = 0

    def _try_add(
        memory_type: MemoryType,
        abstract: str,
        *,
        extra_keywords: Iterable[str] = (),
        metadata: Mapping[str, object] | None = None,
    ) -> None:
        nonlocal skipped_sensitive
        normalized = normalize_abstract(abstract)
        if not normalized:
            return
        if is_sensitive_text(
            normalized,
            extra_terms=sensitive_terms,
            excluded_processes=excluded_processes,
        ):
            skipped_sensitive += 1
            return
        candidates.append(
            MemoryCandidate(
                memory_type=memory_type,
                memory_date=summary.summary_date,
                abstract=normalized,
                keywords=extract_keywords(normalized, extra_keywords),
                metadata=dict(metadata or {}),
            )
        )

    payload = summary.payload
    active_s = (
        analytics.total_active_seconds
        if analytics is not None
        else summary.total_active_usage_seconds
    )
    idle_s = analytics.total_idle_seconds if analytics is not None else summary.total_idle_seconds
    prod_s = (
        analytics.productive_seconds
        if analytics is not None
        else _as_float(payload.get("productive_seconds"))
    )
    neutral_s = (
        analytics.neutral_seconds
        if analytics is not None
        else _as_float(payload.get("neutral_seconds"))
    )
    unprod_s = (
        analytics.unproductive_seconds
        if analytics is not None
        else _as_float(payload.get("unproductive_seconds"))
    )
    switches = (
        analytics.total_context_switches
        if analytics is not None
        else _as_int(payload.get("context_switch_count"))
    )
    distraction_score = (
        analytics.distraction_score
        if analytics is not None
        else _as_float(payload.get("distraction_score"))
    )
    trend = (
        analytics.productivity_trend
        if analytics is not None
        else _as_float(payload.get("productivity_trend"))
    )
    peak_hour: int | None = (
        analytics.peak_productive_hour
        if analytics is not None
        else (
            _as_int(payload.get("peak_productive_hour"))
            if payload.get("peak_productive_hour") is not None
            else None
        )
    )

    # User-approved goals are allowed even when a day has zero recorded observations.
    for raw_goal in goals:
        goal_text = normalize_abstract(raw_goal)
        if goal_text:
            _try_add(
                "goal_context",
                f"Daily goal on {summary.summary_date.isoformat()}: {goal_text}.",
                extra_keywords=("goal", "target"),
                metadata={"source": "user_goal"},
            )

    if active_s <= 0.0 and idle_s <= 0.0:
        return candidates, skipped_sensitive

    cat_map: dict[str, float] = {}
    raw_cats = (
        analytics.category_durations
        if analytics is not None
        else (summary.category_durations_seconds)
    )
    for cat_key, seconds in raw_cats.items():
        if seconds > 0.0:
            norm = normalize_stored_category(cat_key)
            cat_map[norm] = cat_map.get(norm, 0.0) + float(seconds)
    top_cats = sorted(cat_map.items(), key=lambda item: -item[1])[:3]
    top_cat_labels = [f"{category_label(cat)} ({format_duration(sec)})" for cat, sec in top_cats]
    top_cat_names = [cat for cat, _sec in top_cats]

    # 1. Daily summary memory
    parts = [
        f"On {summary.summary_date.isoformat()}, active time was {format_duration(active_s)}",
        f"with {format_duration(prod_s)} productive, {format_duration(neutral_s)} neutral,",
        f"{format_duration(unprod_s)} unproductive, and {format_duration(idle_s)} idle.",
    ]
    if top_cat_labels:
        parts.append(f"Top categories: {', '.join(top_cat_labels)}.")
    if peak_hour is not None and 0 <= peak_hour <= 23:
        parts.append(f"Peak productive hour: {peak_hour:02d}:00.")
    _try_add(
        "daily_summary",
        " ".join(parts),
        extra_keywords=top_cat_names,
        metadata={
            "active_seconds": round(active_s, 1),
            "productive_seconds": round(prod_s, 1),
            "unproductive_seconds": round(unprod_s, 1),
            "neutral_seconds": round(neutral_s, 1),
            "idle_seconds": round(idle_s, 1),
            "top_categories": top_cat_names,
            "trend": round(trend, 3),
        },
    )

    # 2. Top sustained work sessions (>= 10 min)
    sessions_source: list[tuple[str, float, int]] = []
    if analytics is not None:
        sessions_source = [
            (normalize_stored_category(ws.category), ws.duration_seconds, ws.observation_count)
            for ws in analytics.work_sessions
            if ws.duration_seconds >= _MIN_SESSION_SECONDS
        ]
    else:
        raw_sessions = payload.get("work_sessions")
        if isinstance(raw_sessions, list):
            for entry in raw_sessions:
                if not isinstance(entry, dict):
                    continue
                dur = _as_float(entry.get("duration_seconds"))
                if dur < _MIN_SESSION_SECONDS:
                    continue
                cat = normalize_stored_category(str(entry.get("category", "unknown")))
                obs_cnt = _as_int(entry.get("observation_count"), 1)
                sessions_source.append((cat, dur, obs_cnt))
    sessions_source.sort(key=lambda item: -item[1])
    for cat, dur, obs_cnt in sessions_source[:_MAX_WORK_SESSIONS]:
        label = category_label(cat)
        _try_add(
            "work_session",
            (
                f"Sustained {label} work session of {format_duration(dur)} "
                f"({obs_cnt} observation(s)) on {summary.summary_date.isoformat()}."
            ),
            extra_keywords=(cat, label, "session", "focus"),
            metadata={"category": cat, "duration_seconds": round(dur, 1), "count": obs_cnt},
        )

    # 3. Focus pattern memory
    if active_s >= 300.0:
        focus_bits = [
            f"Focus pattern on {summary.summary_date.isoformat()}:",
            f"{switches} context switch(es)",
        ]
        if active_s > 0.0:
            prod_pct = round((prod_s / active_s) * 100.0)
            focus_bits.append(f"and {prod_pct}% productive share")
        if peak_hour is not None and 0 <= peak_hour <= 23:
            focus_bits.append(f"with peak output around {peak_hour:02d}:00")
        _try_add(
            "focus_pattern",
            " ".join(focus_bits) + ".",
            extra_keywords=("focus", "context_switch", *top_cat_names),
            metadata={
                "context_switch_count": switches,
                "distraction_score": round(distraction_score, 3),
                "peak_productive_hour": peak_hour,
            },
        )

    # 4. Distraction pattern memory (only when meaningful evidence exists)
    if unprod_s >= _MIN_DISTRACTION_SECONDS or distraction_score >= _MIN_DISTRACTION_SCORE:
        unprod_ratio = round((unprod_s / active_s) * 100.0) if active_s > 0 else 0
        _try_add(
            "distraction_pattern",
            (
                f"Distraction pattern on {summary.summary_date.isoformat()}: "
                f"{format_duration(unprod_s)} unproductive ({unprod_ratio}% of active time), "
                f"distraction score {distraction_score:.2f}, {switches} context switch(es)."
            ),
            extra_keywords=("distraction", "unproductive", "switches"),
            metadata={
                "unproductive_seconds": round(unprod_s, 1),
                "distraction_score": round(distraction_score, 3),
                "context_switch_count": switches,
            },
        )

    # 5. Stored recommendation outcomes (derived AI or local recommendations only)
    ai_status = str(payload.get("ai_summary_status", ""))
    if ai_status in {"generated", "local", "fallback_local"}:
        rec_fragments: list[str] = []
        for key in ("productivity_patterns", "improvement_suggestions", "priorities_for_tomorrow"):
            raw_items = payload.get(key)
            if isinstance(raw_items, list) and raw_items:
                first = normalize_abstract(str(raw_items[0]))
                if first:
                    rec_fragments.append(f"{key.replace('_', ' ')}: {first}")
        if rec_fragments:
            _try_add(
                "recommendation_outcome",
                (
                    f"Recommendations on {summary.summary_date.isoformat()} ({ai_status}): "
                    + " | ".join(rec_fragments)
                ),
                extra_keywords=("recommendation", "improvement", *top_cat_names),
                metadata={"ai_summary_status": ai_status},
            )

    return candidates, skipped_sensitive
