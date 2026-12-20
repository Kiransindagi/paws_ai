"""Human-quality, evidence-based AI Coach and insight generation.

Produces natural, supportive, actionable guidance grounded strictly in measured
durations, deterministic analytics, learning breakdowns, and optional historical
memory. Never fabricates data for empty days, never claims topic mastery, and
never includes raw OCR text or screenshots in prompts or evidence strings.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from paws_ai.core.taxonomy import category_label, normalize_stored_category
from paws_ai.intelligence.classification.classifier import strip_thinking_blocks
from paws_ai.intelligence.providers.base import AIProviderError, AIRequest

if TYPE_CHECKING:
    from paws_ai.dashboard.data import DaySnapshot, SevenDayPoint
    from paws_ai.intelligence.analytics.engine import DailyAnalytics
    from paws_ai.intelligence.learning.models import LearningReport
    from paws_ai.intelligence.memory.models import RetrievedMemory
    from paws_ai.intelligence.providers.manager import AIProviderManager

CoachSection = Literal["summary", "observation", "improvement", "focus", "learning", "next_action"]
CoachBasis = Literal["Measured", "Deterministic", "Memory", "AI"]
CoachTone = Literal["positive", "neutral", "attention"]

_MAX_AI_FIELD_CHARS = 260
_COACH_AI_KEYS = (
    "daily_summary",
    "focus_recommendation",
    "learning_recommendation",
    "next_action",
)


@dataclass(frozen=True)
class CoachItem:
    """Single coaching insight with explicit basis and privacy-safe evidence ref."""

    text: str
    section: CoachSection
    basis: CoachBasis
    evidence_ref: str
    tone: CoachTone = "neutral"


@dataclass(frozen=True)
class CoachReport:
    """Structured coaching output grouped into actionable sections."""

    daily_summary: str = ""
    key_observations: list[CoachItem] = field(default_factory=list)
    areas_for_improvement: list[CoachItem] = field(default_factory=list)
    focus_recommendations: list[CoachItem] = field(default_factory=list)
    learning_recommendations: list[CoachItem] = field(default_factory=list)
    suggested_next_actions: list[CoachItem] = field(default_factory=list)
    generated_by: str = "deterministic"
    has_data: bool = False

    def all_items(self) -> list[CoachItem]:
        """Return all structured coaching items in display priority order."""
        return [
            *self.key_observations,
            *self.areas_for_improvement,
            *self.focus_recommendations,
            *self.learning_recommendations,
            *self.suggested_next_actions,
        ]


def _fmt_duration(seconds: float) -> str:
    total = int(max(0.0, round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    if hours:
        if minutes:
            return f"{hours}h {minutes}m"
        return f"{hours}h"
    if minutes == 0:
        return "under a minute"
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


def _fmt_compact(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def _category_seconds(category_map: Mapping[str, float], *names: str) -> float:
    total = 0.0
    targets = set(names)
    for raw_cat, secs in category_map.items():
        if normalize_stored_category(raw_cat) in targets and secs > 0.0:
            total += float(secs)
    return total


def _clean_text(value: object, max_chars: int = _MAX_AI_FIELD_CHARS) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.split()).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


def _top_topic_phrase(learning: LearningReport | None) -> str:
    if learning is None or not learning.subject_durations:
        return "new material"
    top_topic = next(iter(learning.subject_durations.keys()))
    if top_topic.lower() in {"learning", "unknown", "other"}:
        return "new material"
    return top_topic


def _extract_json_object(raw: str) -> Mapping[str, object] | None:
    cleaned = strip_thinking_blocks(raw).strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def build_coach_report(
    day_snapshot: DaySnapshot | None,
    analytics: DailyAnalytics | None = None,
    learning: LearningReport | None = None,
    *,
    trend: Sequence[SevenDayPoint] = (),
    memory_items: Sequence[RetrievedMemory] = (),
    ai_recommendations: Mapping[str, Sequence[str]] | None = None,
    ai_model_name: str | None = None,
) -> CoachReport:
    """Build a human-quality, evidence-grounded coaching report for one day.

    Returns ``has_data=False`` with empty lists when no active work was recorded.
    """
    if day_snapshot is None or day_snapshot.active_seconds <= 0.0:
        return CoachReport(has_data=False)

    total_active = float(day_snapshot.active_seconds)
    productive = float(day_snapshot.productive_seconds)
    unproductive = float(day_snapshot.unproductive_seconds)
    cats = day_snapshot.category_seconds

    unknown_secs = _category_seconds(cats, "unknown", "other")
    unknown_share = unknown_secs / total_active if total_active > 0.0 else 0.0
    coding_secs = _category_seconds(cats, "coding")
    debugging_secs = _category_seconds(cats, "debugging")
    dev_secs = coding_secs + debugging_secs
    research_secs = _category_seconds(cats, "research")
    writing_secs = _category_seconds(cats, "writing")
    switches = (
        int(analytics.total_context_switches)
        if analytics is not None
        else int(day_snapshot.context_switch_count)
    )
    active_phrase = _fmt_duration(total_active)
    active_compact = _fmt_compact(total_active)

    observations: list[CoachItem] = []
    improvements: list[CoachItem] = []
    focus_recs: list[CoachItem] = []
    learning_recs: list[CoachItem] = []
    next_actions: list[CoachItem] = []

    summary_parts: list[str] = []

    # 1. High-unknown activity (human-friendly phrasing, never robotic percentages-as-title)
    if unknown_share >= 0.50:
        unk_pct = int(round(unknown_share * 100))
        if switches >= 10:
            summary_text = (
                f"You spent {active_phrase} working today, but most activity couldn't be "
                "identified confidently. You also switched applications frequently. "
                "Try completing one focused task before moving on."
            )
            improvements.append(
                CoachItem(
                    text=(
                        "Frequent app switching combined with limited context made your day "
                        "harder to stay centered on."
                    ),
                    section="improvement",
                    basis="Deterministic",
                    evidence_ref=(
                        f"Measured: {active_compact} active, {unk_pct}% unknown, "
                        f"{switches} app switches"
                    ),
                    tone="attention",
                )
            )
        else:
            summary_text = (
                f"You spent {active_phrase} working today, but most activity couldn't be "
                "identified confidently."
            )
        summary_parts.append(summary_text)
        observations.append(
            CoachItem(
                text=summary_text,
                section="observation",
                basis="Measured",
                evidence_ref=(
                    f"Measured: {active_compact} active, {unk_pct}% unknown, "
                    f"{switches} app switches"
                ),
                tone="neutral",
            )
        )
        next_actions.append(
            CoachItem(
                text=(
                    "Keep window titles or OCR context enabled so PAWS AI can give you more "
                    "specific focus feedback, and finish one task before switching apps."
                ),
                section="next_action",
                basis="Deterministic",
                evidence_ref=f"Measured: {unk_pct}% unidentified active time",
                tone="neutral",
            )
        )
    else:
        non_zero = [
            (cat, secs)
            for cat, secs in cats.items()
            if secs > 0.0 and normalize_stored_category(cat) not in {"unknown", "other", "idle"}
        ]
        if non_zero:
            top_cat, top_secs = max(non_zero, key=lambda item: item[1])
            top_name = category_label(top_cat).lower()
            if productive >= total_active * 0.60:
                summary_parts.append(
                    f"You spent {active_phrase} active today, with most of your time focused on "
                    f"{top_name}."
                )
            else:
                summary_parts.append(
                    f"You logged {active_phrase} of active time today, spending the largest share "
                    f"on {top_name}."
                )
            observations.append(
                CoachItem(
                    text=(
                        f"Most of your identified time went toward {top_name} "
                        f"({_fmt_duration(top_secs)} of {active_phrase} active)."
                    ),
                    section="observation",
                    basis="Measured",
                    evidence_ref=(
                        f"Measured: {_fmt_compact(top_secs)} {category_label(top_cat)} / "
                        f"{active_compact} active"
                    ),
                    tone="positive" if top_cat in {"coding", "learning", "research"} else "neutral",
                )
            )
        else:
            summary_parts.append(f"You spent {active_phrase} active today.")

    # 2. Sustained productive focus vs frequent switching
    if productive >= 1500.0 and switches <= 10:
        observations.append(
            CoachItem(
                text=(
                    f"You maintained steady momentum with {_fmt_duration(productive)} of "
                    "productive work and minimal context switching."
                ),
                section="observation",
                basis="Deterministic",
                evidence_ref=(
                    f"Measured: {_fmt_compact(productive)} productive, {switches} switches"
                ),
                tone="positive",
            )
        )

    # 3. Interrupted coding
    if dev_secs >= 900.0 and switches >= 10:
        code_dur = _fmt_duration(dev_secs)
        focus_recs.append(
            CoachItem(
                text=(
                    f"You spent {code_dur} coding with several interruptions. Consider grouping "
                    "notifications and protecting a 25-minute uninterrupted session."
                ),
                section="focus",
                basis="Deterministic",
                evidence_ref=(
                    f"Measured: {_fmt_compact(dev_secs)} coding/debugging, "
                    f"{switches} context switches"
                ),
                tone="attention",
            )
        )
        next_actions.append(
            CoachItem(
                text=(
                    "Mute non-urgent notifications and start one 25-minute "
                    "uninterrupted coding block."
                ),
                section="next_action",
                basis="Deterministic",
                evidence_ref=f"Measured: {switches} context switches during development",
                tone="neutral",
            )
        )
    elif switches >= 15 and unknown_share < 0.50:
        focus_recs.append(
            CoachItem(
                text=(
                    "You moved between apps frequently today. Batching related tasks together "
                    "may help reduce mental friction."
                ),
                section="focus",
                basis="Deterministic",
                evidence_ref=f"Measured: {switches} context switches across {active_compact}",
                tone="attention",
            )
        )

    # 4. Learning balance (passive tutorials vs active/applied practice)
    if learning is not None and learning.has_data:
        passive = float(learning.passive_seconds)
        practice = float(learning.active_seconds + learning.applied_seconds)
        topic_phrase = _top_topic_phrase(learning)
        if passive >= 600.0 and practice < passive * 0.4:
            learning_recs.append(
                CoachItem(
                    text=(
                        f"You spent {_fmt_duration(passive)} learning {topic_phrase} through "
                        "tutorials. Try implementing one concept before starting another video."
                    ),
                    section="learning",
                    basis="Deterministic",
                    evidence_ref=(
                        f"Measured: {_fmt_compact(passive)} passive vs "
                        f"{_fmt_compact(practice)} active/applied learning"
                    ),
                    tone="neutral",
                )
            )
            next_actions.append(
                CoachItem(
                    text=f"Build a small hands-on example using one idea from {topic_phrase}.",
                    section="next_action",
                    basis="Deterministic",
                    evidence_ref=f"Measured: {_fmt_compact(passive)} tutorial time logged",
                    tone="neutral",
                )
            )
        elif passive >= 300.0 and practice >= 300.0:
            observations.append(
                CoachItem(
                    text=(
                        f"You paired {_fmt_duration(passive)} of study with "
                        f"{_fmt_duration(practice)} of active practice on {topic_phrase}."
                    ),
                    section="observation",
                    basis="Deterministic",
                    evidence_ref=(
                        f"Measured: {_fmt_compact(passive)} passive, "
                        f"{_fmt_compact(practice)} active/applied"
                    ),
                    tone="positive",
                )
            )

        if learning.research_seconds >= 600.0 and writing_secs < 180.0:
            learning_recs.append(
                CoachItem(
                    text=(
                        f"You spent {_fmt_duration(learning.research_seconds)} exploring "
                        "technical and research material today. Consider writing a short summary "
                        "of the most useful idea before moving to another resource."
                    ),
                    section="learning",
                    basis="Deterministic",
                    evidence_ref=(
                        f"Measured: {_fmt_compact(learning.research_seconds)} research across "
                        f"{max(1, len(learning.subject_durations))} topic(s)"
                    ),
                    tone="neutral",
                )
            )
    elif research_secs >= 600.0 and writing_secs < 180.0:
        learning_recs.append(
            CoachItem(
                text=(
                    f"You spent {_fmt_duration(research_secs)} reading research material today. "
                    "Jotting down two key takeaways can help retain what you explored."
                ),
                section="learning",
                basis="Deterministic",
                evidence_ref=f"Measured: {_fmt_compact(research_secs)} research",
                tone="neutral",
            )
        )

    # 5. Distraction / unproductive balance
    if unproductive > productive and unproductive >= 300.0:
        improvements.append(
            CoachItem(
                text=(
                    f"Entertainment and social time ({_fmt_duration(unproductive)}) outweighed "
                    f"productive work ({_fmt_duration(productive)}) today. A short, protected "
                    "focus block can help reset your rhythm."
                ),
                section="improvement",
                basis="Deterministic",
                evidence_ref=(
                    f"Measured: {_fmt_compact(unproductive)} unproductive vs "
                    f"{_fmt_compact(productive)} productive"
                ),
                tone="attention",
            )
        )
        if not next_actions:
            next_actions.append(
                CoachItem(
                    text=(
                        "Try one 20-minute distraction-free block before opening "
                        "entertainment tabs."
                    ),
                    section="next_action",
                    basis="Deterministic",
                    evidence_ref=f"Measured: {_fmt_compact(unproductive)} unproductive time",
                    tone="neutral",
                )
            )

    # 6. Recent multi-day trend comparison
    populated_prev = [pt for pt in trend[:-1] if pt.has_data and pt.total_seconds > 0.0]
    if populated_prev:
        avg_prod = sum(pt.productive_seconds for pt in populated_prev) / len(populated_prev)
        if avg_prod > 0.0 and productive >= avg_prod * 1.15:
            observations.append(
                CoachItem(
                    text=(
                        f"Your productive time is ahead of your recent {len(populated_prev)}-day "
                        "average."
                    ),
                    section="observation",
                    basis="Deterministic",
                    evidence_ref=(
                        f"Measured: {_fmt_compact(productive)} today vs "
                        f"{_fmt_compact(avg_prod)} average"
                    ),
                    tone="positive",
                )
            )

    # 7. Optional historical memory context
    for mem in memory_items:
        kind = mem.record.memory_type.replace("_", " ")
        observations.append(
            CoachItem(
                text=mem.record.abstract,
                section="observation",
                basis="Memory",
                evidence_ref=(
                    f"Historical {kind} from {mem.record.memory_date.isoformat()} "
                    f"({mem.retrieval_mode})"
                ),
                tone="neutral",
            )
        )

    # 8. Stored AI recommendations (only when explicitly generated)
    generated_by = "deterministic"
    resolved_recs = (
        ai_recommendations
        if ai_recommendations is not None
        else (day_snapshot.recommendations if day_snapshot.ai_status == "generated" else None)
    )
    if resolved_recs and (ai_recommendations is not None or day_snapshot.ai_status == "generated"):
        model_label = ai_model_name or day_snapshot.model_name or "configured model"
        ev = f"AI Coach ({model_label})"
        added_ai = False
        for text in resolved_recs.get("achievements", ()):
            cleaned = _clean_text(text)
            if cleaned:
                observations.append(
                    CoachItem(
                        text=cleaned,
                        section="observation",
                        basis="AI",
                        evidence_ref=ev,
                        tone="positive",
                    )
                )
                added_ai = True
        for text in resolved_recs.get("potential_distractions", ()):
            cleaned = _clean_text(text)
            if cleaned:
                improvements.append(
                    CoachItem(
                        text=cleaned,
                        section="improvement",
                        basis="AI",
                        evidence_ref=ev,
                        tone="attention",
                    )
                )
                added_ai = True
        for text in resolved_recs.get("improvement_suggestions", ()):
            cleaned = _clean_text(text)
            if cleaned:
                focus_recs.append(
                    CoachItem(
                        text=cleaned,
                        section="focus",
                        basis="AI",
                        evidence_ref=ev,
                        tone="neutral",
                    )
                )
                added_ai = True
        for text in resolved_recs.get("priorities_for_tomorrow", ()):
            cleaned = _clean_text(text)
            if cleaned:
                next_actions.append(
                    CoachItem(
                        text=cleaned,
                        section="next_action",
                        basis="AI",
                        evidence_ref=ev,
                        tone="neutral",
                    )
                )
                added_ai = True
        if added_ai:
            generated_by = "hybrid_ai"

    return CoachReport(
        daily_summary=" ".join(summary_parts).strip(),
        key_observations=observations,
        areas_for_improvement=improvements,
        focus_recommendations=focus_recs,
        learning_recommendations=learning_recs,
        suggested_next_actions=next_actions,
        generated_by=generated_by,
        has_data=True,
    )


def enhance_coach_with_ai(
    base_report: CoachReport,
    provider_manager: AIProviderManager | None,
    model_name: str,
    *,
    aggregate_metrics: Mapping[str, object],
) -> CoachReport:
    """Optionally enrich a deterministic CoachReport using aggregate metrics only.

    Never sends raw OCR text or screenshots. Preserves all deterministic/measured
    items and returns ``base_report`` unchanged on any provider error or bad JSON.
    """
    if not base_report.has_data or provider_manager is None or not model_name.strip():
        return base_report

    system_prompt = (
        "You are a supportive, concise human productivity and learning coach. "
        "Using ONLY the supplied aggregate metrics JSON, return ONE JSON object with keys: "
        + ", ".join(_COACH_AI_KEYS)
        + ". Each value must be a single short plain-text sentence. "
        "Be natural and actionable. Address the user in second person ('You...'). "
        "Do not invent apps, websites, achievements, or mastery. "
        "Do not say 'Unknown led your active time'."
    )
    user_prompt = "Aggregate metrics:\n" + json.dumps(
        dict(aggregate_metrics),
        ensure_ascii=True,
        separators=(",", ":"),
    )

    try:
        response = provider_manager.generate(
            AIRequest(
                model=model_name,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_format="json",
                max_output_tokens=384,
            ),
            check_resources=False,
        )
    except AIProviderError:
        return base_report
    except Exception:
        return base_report

    parsed: Mapping[str, object] | None = (
        response.parsed_json if isinstance(response.parsed_json, dict) else None
    )
    if parsed is None:
        parsed = _extract_json_object(response.text)
    if parsed is None:
        return base_report

    ev = f"AI Coach ({response.model or model_name})"
    ai_summary = _clean_text(parsed.get("daily_summary"))
    ai_focus = _clean_text(parsed.get("focus_recommendation"))
    ai_learning = _clean_text(parsed.get("learning_recommendation"))
    ai_next = _clean_text(parsed.get("next_action"))

    if not any((ai_summary, ai_focus, ai_learning, ai_next)):
        return base_report

    focus_recs = list(base_report.focus_recommendations)
    learning_recs = list(base_report.learning_recommendations)
    next_actions = list(base_report.suggested_next_actions)

    if ai_focus:
        focus_recs.append(CoachItem(text=ai_focus, section="focus", basis="AI", evidence_ref=ev))
    if ai_learning:
        learning_recs.append(
            CoachItem(text=ai_learning, section="learning", basis="AI", evidence_ref=ev)
        )
    if ai_next:
        next_actions.append(
            CoachItem(text=ai_next, section="next_action", basis="AI", evidence_ref=ev)
        )

    return CoachReport(
        daily_summary=ai_summary or base_report.daily_summary,
        key_observations=list(base_report.key_observations),
        areas_for_improvement=list(base_report.areas_for_improvement),
        focus_recommendations=focus_recs,
        learning_recommendations=learning_recs,
        suggested_next_actions=next_actions,
        generated_by="hybrid_ai",
        has_data=True,
    )
