"""Local AI daily summaries built from aggregate activity data only.

The model never receives window titles, OCR text, or per-observation records.
It sees category totals and counts. If the local runtime is unavailable or
returns an invalid response, the caller keeps the deterministic local aggregate
with empty recommendation lists instead of inventing content.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta

from paws_ai.core.taxonomy import normalize_stored_category
from paws_ai.intelligence.analytics.engine import (
    AnalyticsEngine,
    DailyAnalytics,
    analytics_to_summary_dict,
    compute_daily_analytics,
    format_duration,
)
from paws_ai.intelligence.providers.base import (
    AIProviderError,
    AIRequest,
    InvalidResponseError,
    is_ai_provider,
)
from paws_ai.intelligence.providers.manager import AIProviderManager
from paws_ai.intelligence.providers.ollama import LocalAIError
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import DailySummary


def build_daily_summary(
    summary_date: date,
    observations: Sequence[ActivityObservation],
    generated_at: datetime,
    *,
    analytics: DailyAnalytics | None = None,
) -> DailySummary:
    """Build a deterministic daily summary with persisted analytics metrics."""
    active_seconds = sum(
        observation.duration_seconds
        for observation in observations
        if not observation.is_idle
    )
    idle_seconds = sum(
        observation.duration_seconds
        for observation in observations
        if observation.is_idle
    )
    categories: defaultdict[str, float] = defaultdict(float)
    for observation in observations:
        if not observation.is_idle:
            normalized = normalize_stored_category(observation.activity_category)
            categories[normalized] += observation.duration_seconds

    computed_analytics = (
        analytics
        if analytics is not None
        else compute_daily_analytics(summary_date, observations)
    )
    category_totals = dict(categories)
    payload: dict[str, object] = {
        "summary_date": summary_date.isoformat(),
        "summary_method": "local_aggregate_v1",
        "total_active_computer_usage_seconds": active_seconds,
        "total_idle_seconds": idle_seconds,
        "category_durations_seconds": category_totals,
        "achievements": [],
        "potential_distractions": [],
        "productivity_patterns": [],
        "improvement_suggestions": [],
        "priorities_for_tomorrow": [],
        **analytics_to_summary_dict(computed_analytics),
    }
    return DailySummary(
        summary_date=summary_date,
        generated_at=generated_at,
        total_active_usage_seconds=active_seconds,
        total_idle_seconds=idle_seconds,
        category_durations_seconds=category_totals,
        observation_count=len(observations),
        payload=payload,
    )

RECOMMENDATION_KEYS = (
    "achievements",
    "potential_distractions",
    "productivity_patterns",
    "improvement_suggestions",
    "priorities_for_tomorrow",
)
_MAX_ITEMS = 3  # User requested 3 actionable recommendations
_MAX_ITEM_CHARS = 240


class SummaryPrompt:
    """Builds a privacy-bounded prompt from aggregate durations only."""

    @staticmethod
    def build(
        summary_date: date,
        active_seconds: float,
        idle_seconds: float,
        category_durations_seconds: Mapping[str, float],
        analytics_engine: AnalyticsEngine | None = None,
        *,
        analytics: DailyAnalytics | None = None,
    ) -> tuple[str, str]:
        # Build base aggregate
        aggregate: dict[str, object] = {
            "date": summary_date.isoformat(),
            "active_seconds": round(active_seconds, 1),
            "idle_seconds": round(idle_seconds, 1),
            "category_seconds": {
                str(name): round(float(seconds), 1)
                for name, seconds in sorted(category_durations_seconds.items())
            },
        }

        # Prefer pre-computed analytics so summary prompts work before commit.
        resolved_analytics = analytics
        if resolved_analytics is None and analytics_engine is not None:
            resolved_analytics = analytics_engine.get_analytics_for_date(summary_date)

        if resolved_analytics is not None:
            aggregate["analytics"] = {
                "productive_seconds": round(resolved_analytics.productive_seconds, 1),
                "unproductive_seconds": round(resolved_analytics.unproductive_seconds, 1),
                "neutral_seconds": round(resolved_analytics.neutral_seconds, 1),
                "work_sessions": [
                    {
                        "category": ws.category,
                        "duration_seconds": round(ws.duration_seconds, 1),
                        "observation_count": ws.observation_count,
                    }
                    for ws in resolved_analytics.work_sessions
                ],
                "context_switch_count": resolved_analytics.total_context_switches,
                "idle_periods": [
                    {
                        "duration_seconds": round(ip.duration_seconds, 1),
                        "started_at": ip.started_at.isoformat(),
                        "ended_at": ip.ended_at.isoformat(),
                    }
                    for ip in resolved_analytics.idle_periods
                ],
                "productivity_trend": round(resolved_analytics.productivity_trend, 2),
                "distraction_score": round(resolved_analytics.distraction_score, 2),
            }

        system = (
            "You write a concise, supportive daily productivity summary from "
            "aggregate category durations and analytics. Return only one JSON object with "
            "exactly these keys: " + ", ".join(RECOMMENDATION_KEYS) + ". Each "
            "value is a list of at most three short plain-text strings. Do not "
            "invent applications, websites, or content that is not present in "
            "the category names or analytics. Do not mention exact durations as facts beyond "
            "the supplied numbers. Be specific and actionable."
        )
        user = "Aggregate data:\n" + json.dumps(
            aggregate, ensure_ascii=True, separators=(",", ":")
        )
        return system, user


def validate_recommendations(response: Mapping[str, object]) -> dict[str, list[str]]:
    """Return a clean recommendation payload or raise LocalAIError."""
    if set(response) != set(RECOMMENDATION_KEYS):
        raise LocalAIError("Summary response had unexpected keys.")
    cleaned: dict[str, list[str]] = {}
    for key in RECOMMENDATION_KEYS:
        value = response[key]
        if not isinstance(value, list):
            raise LocalAIError(f"Summary field {key} must be a list.")
        items: list[str] = []
        for item in value[:_MAX_ITEMS]:
            if not isinstance(item, str):
                raise LocalAIError(f"Summary field {key} must contain strings.")
            text = " ".join(item.split())[:_MAX_ITEM_CHARS]
            if text:
                items.append(text)
        cleaned[key] = items
    return cleaned


def build_summary_with_optional_ai(
    provider,
    get_preferences: Callable[[], LocalAISettings],
    analytics_engine: AnalyticsEngine | None = None,
    *,
    fallback_to_local: bool = False,
):
    """Return a RetentionManager-compatible summary generator.

    ``get_preferences`` is read on every summary so changes made in the
    settings dialog apply to the next maintenance run. Analytics are computed
    independently of Ollama and before summary persistence. When local AI is
    enabled and responds with valid JSON, recommendations are added. If
    ``fallback_to_local`` is True, Ollama failures fall back to deterministic
    local recommendations while preserving full analytics; otherwise the error
    propagates so ``RetentionManager`` keeps detail observations for retry.
    """

    def generate(
        summary_date: date,
        observations: Sequence[ActivityObservation],
        generated_at: datetime,
    ) -> DailySummary:
        previous_days = (
            analytics_engine.get_rolling_history(summary_date - timedelta(days=1)).days
            if analytics_engine is not None
            else None
        )
        daily_analytics = compute_daily_analytics(summary_date, observations, previous_days)
        base = build_daily_summary(
            summary_date,
            observations,
            generated_at,
            analytics=daily_analytics,
        )
        preferences = get_preferences()
        model_name = preferences.model_name
        enabled = preferences.local_ai_enabled and preferences.activity_insights_enabled
        if not enabled or provider is None:
            payload = dict(base.payload, ai_summary_status="disabled")
            return _with_payload(base, payload)
        system, user = SummaryPrompt.build(
            summary_date,
            base.total_active_usage_seconds,
            base.total_idle_seconds,
            base.category_durations_seconds,
            analytics_engine,
            analytics=daily_analytics,
        )
        try:
            if isinstance(provider, AIProviderManager):
                ai_response = provider.generate(
                    AIRequest(
                        model=model_name,
                        system_prompt=system,
                        user_prompt=user,
                        response_format="json",
                    ),
                    check_resources=False,
                )
                result_payload = ai_response.parsed_json
                if result_payload is None:
                    raise InvalidResponseError("Summary provider returned no JSON object.")
            elif is_ai_provider(provider):
                ai_response = provider.generate(
                    AIRequest(
                        model=model_name,
                        system_prompt=system,
                        user_prompt=user,
                        response_format="json",
                    )
                )
                result_payload = ai_response.parsed_json
                if result_payload is None:
                    raise InvalidResponseError("Summary provider returned no JSON object.")
            else:
                response = provider.chat_json(
                    model_name,
                    system,
                    user,
                )
                result_payload = response.result
            recommendations = validate_recommendations(result_payload)
        except (AIProviderError, LocalAIError) as error:
            if fallback_to_local:
                fallback = build_local_summary(
                    summary_date,
                    observations,
                    generated_at,
                    analytics=daily_analytics,
                )
                payload = dict(
                    fallback.payload,
                    ai_summary_status="fallback_local",
                    ai_summary_error=type(error).__name__,
                )
                return _with_payload(fallback, payload)
            # Propagate so RetentionManager marks the day failed and keeps its
            # observations. Silently committing an aggregate here would let
            # detail be deleted without the requested AI summary.
            raise
        payload = dict(base.payload, **recommendations, ai_summary_status="generated")
        payload["ai_summary_model"] = model_name
        return _with_payload(base, payload)

    return generate


def _with_payload(base: DailySummary, payload: dict[str, object]) -> DailySummary:
    from dataclasses import replace

    return replace(base, payload=payload)


# --- Local deterministic fallback summary (no AI required) ---

def build_local_summary(
    summary_date: date,
    observations: Sequence[ActivityObservation],
    generated_at: datetime,
    analytics_engine: AnalyticsEngine | None = None,
    *,
    analytics: DailyAnalytics | None = None,
) -> DailySummary:
    """Build a deterministic local summary with heuristic recommendations."""
    resolved_analytics = analytics
    if resolved_analytics is None:
        if analytics_engine is not None:
            previous = analytics_engine.get_rolling_history(summary_date - timedelta(days=1)).days
            resolved_analytics = compute_daily_analytics(summary_date, observations, previous)
        else:
            resolved_analytics = compute_daily_analytics(summary_date, observations)

    base = build_daily_summary(
        summary_date,
        observations,
        generated_at,
        analytics=resolved_analytics,
    )

    recommendations: dict[str, list[str]] = {
        "achievements": [],
        "potential_distractions": [],
        "productivity_patterns": [],
        "improvement_suggestions": [],
        "priorities_for_tomorrow": [],
    }

    if observations or resolved_analytics.total_active_seconds > 0:
        _generate_local_recommendations(resolved_analytics, recommendations)

    payload = dict(base.payload, **recommendations, ai_summary_status="local")
    return _with_payload(base, payload)


def _generate_local_recommendations(
    analytics,
    recommendations: dict[str, list[str]],
) -> None:
    """Generate heuristic recommendations from analytics."""
    # Achievements
    if analytics.work_sessions:
        longest = max(analytics.work_sessions, key=lambda ws: ws.duration_seconds)
        hours = int(longest.duration_seconds // 3600)
        minutes = int((longest.duration_seconds % 3600) // 60)
        if hours > 0:
            recommendations["achievements"].append(
                f"Completed a {hours}h {minutes}m focused session on {longest.category}"
            )
        else:
            recommendations["achievements"].append(
                f"Maintained focus on {longest.category} for {minutes} minutes"
            )

    if analytics.productive_seconds > 3600:  # > 1 hour
        recommendations["achievements"].append(
            f"Accumulated {format_duration(analytics.productive_seconds)} of productive work"
        )

    # Potential distractions
    if analytics.unproductive_seconds > analytics.productive_seconds:
        recommendations["potential_distractions"].append(
            "Unproductive time exceeded productive time — consider scheduling focus blocks"
        )
    elif analytics.unproductive_seconds > 1800:  # > 30 min
        recommendations["potential_distractions"].append(
            f"Spent {format_duration(analytics.unproductive_seconds)} on entertainment/browsing"
        )

    if analytics.context_switches and len(analytics.context_switches) > 20:
        recommendations["potential_distractions"].append(
            f"High context switching detected ({len(analytics.context_switches)} switches)"
        )

    # Productivity patterns
    if analytics.peak_productive_hour is not None:
        recommendations["productivity_patterns"].append(
            f"Peak productivity around {analytics.peak_productive_hour}:00 — "
            "schedule deep work then"
        )

    if analytics.work_sessions:
        categories = {ws.category for ws in analytics.work_sessions}
        if len(categories) == 1:
            recommendations["productivity_patterns"].append(
                f"Single-category focus day: {list(categories)[0]}"
            )
        else:
            recommendations["productivity_patterns"].append(
                f"Worked across {len(categories)} categories: {', '.join(sorted(categories))}"
            )

    if analytics.idle_periods:
        total_idle = sum(ip.duration_seconds for ip in analytics.idle_periods)
        if total_idle > 3600:
            recommendations["productivity_patterns"].append(
                f"Extended breaks totaling {format_duration(total_idle)} — "
                "consider shorter, more frequent breaks"
            )

    # Improvement suggestions
    if analytics.distraction_score > 0.5:
        recommendations["improvement_suggestions"].append(
            "High distraction score — try website blockers or dedicated focus environment"
        )

    if analytics.context_switches and len(analytics.context_switches) > 15:
        recommendations["improvement_suggestions"].append(
            "Frequent app switching — batch similar tasks to reduce context switching"
        )

    if not analytics.work_sessions:
        recommendations["improvement_suggestions"].append(
            "No sustained focus sessions detected — try the Pomodoro technique "
            "(25min focus / 5min break)"
        )

    if analytics.productivity_trend < -0.2:
        recommendations["improvement_suggestions"].append(
            "Productivity declining vs recent days — review workload and recovery"
        )

    # Priorities for tomorrow
    if analytics.most_productive_category:
        recommendations["priorities_for_tomorrow"].append(
            f"Continue momentum in {analytics.most_productive_category}"
        )

    if analytics.unproductive_seconds > 1800:
        recommendations["priorities_for_tomorrow"].append(
            "Limit entertainment/browsing to scheduled breaks"
        )

    if len(analytics.context_switches) > 10:
        recommendations["priorities_for_tomorrow"].append(
            "Plan task batches to minimize app switching"
        )

    # Ensure each has at most 3 items
    for key in recommendations:
        recommendations[key] = recommendations[key][:3]
