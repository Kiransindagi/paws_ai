"""Unit tests for the human-quality evidence-based AI Coach."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path

from paws_ai.dashboard.data import DashboardData, DaySnapshot
from paws_ai.intelligence.coaching import build_coach_report, enhance_coach_with_ai
from paws_ai.intelligence.learning import LearningReport
from paws_ai.intelligence.providers.base import (
    AIRequest,
    AIResponse,
    PrivacyPolicyError,
    ProviderUnavailableError,
)
from paws_ai.intelligence.summaries.builder import SummaryPrompt, build_daily_summary
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore

TODAY = date(2026, 4, 20)


class _FakeProviderManager:
    def __init__(self, *, text: str = "", error: Exception | None = None) -> None:
        self.text = text
        self.error = error
        self.requests: list[AIRequest] = []

    def generate(self, request: AIRequest, *, check_resources: bool = False) -> AIResponse:
        del check_resources
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        parsed = None
        try:
            data = json.loads(request_text := self.text)
            if isinstance(data, dict):
                parsed = data
        except json.JSONDecodeError:
            request_text = self.text
        return AIResponse(
            text=request_text,
            parsed_json=parsed,
            latency_seconds=0.1,
            provider_id="fake",
            model=request.model,
        )


def _snapshot(
    *,
    active: float = 1440.0,
    productive: float = 0.0,
    unproductive: float = 0.0,
    neutral: float = 0.0,
    categories: dict[str, float] | None = None,
    switches: int = 0,
    ai_status: str = "live_today",
    recommendations: dict[str, list[str]] | None = None,
    model_name: str | None = None,
) -> DaySnapshot:
    return DaySnapshot(
        summary_date=TODAY,
        active_seconds=active,
        idle_seconds=0.0,
        category_seconds=categories or {},
        ai_status=ai_status,
        recommendations=recommendations or {},
        model_name=model_name,
        productive_seconds=productive,
        unproductive_seconds=unproductive,
        neutral_seconds=neutral,
        context_switch_count=switches,
        source="live",
    )


class AICoachTests(unittest.TestCase):
    def test_empty_day_returns_no_data_without_fabrication(self) -> None:
        report = build_coach_report(None)
        self.assertFalse(report.has_data)
        self.assertEqual(report.daily_summary, "")
        self.assertEqual(report.all_items(), [])

        zero_report = build_coach_report(_snapshot(active=0.0))
        self.assertFalse(zero_report.has_data)
        self.assertEqual(zero_report.all_items(), [])

    def test_high_unknown_day_uses_human_phrasing_not_robotic_string(self) -> None:
        snap = _snapshot(
            active=1440.0,
            categories={"unknown": 1280.0, "coding": 160.0},
            productive=160.0,
            neutral=1280.0,
            switches=16,
        )
        report = build_coach_report(snap)
        self.assertTrue(report.has_data)
        all_text = " ".join([report.daily_summary, *(i.text for i in report.all_items())])
        self.assertNotIn("Unknown led your active time", all_text)
        self.assertIn("couldn't be identified confidently", report.daily_summary)
        self.assertIn("switched applications frequently", report.daily_summary)
        self.assertTrue(any("16 app switches" in i.evidence_ref for i in report.all_items()))

    def test_passive_heavy_learning_recommends_hands_on_practice_without_mastery_claim(
        self,
    ) -> None:
        snap = _snapshot(
            active=2100.0,
            productive=2100.0,
            categories={"learning": 2100.0},
        )
        learning = LearningReport(
            summary_date=TODAY,
            total_learning_seconds=2100.0,
            passive_seconds=2100.0,
            active_seconds=0.0,
            applied_seconds=0.0,
            research_seconds=0.0,
            learning_to_implementation_ratio=0.0,
            subject_durations={"Machine Learning": 2100.0},
            has_data=True,
        )
        report = build_coach_report(snap, learning=learning)
        self.assertTrue(report.learning_recommendations)
        rec = report.learning_recommendations[0]
        self.assertIn("Machine Learning", rec.text)
        self.assertIn("implementing one concept", rec.text)
        self.assertNotIn("mastered", rec.text.lower())
        self.assertIn("passive", rec.evidence_ref.lower())

    def test_interrupted_coding_recommends_protected_focus_block(self) -> None:
        snap = _snapshot(
            active=3000.0,
            productive=3000.0,
            categories={"coding": 2400.0, "debugging": 600.0},
            switches=18,
        )
        report = build_coach_report(snap)
        self.assertTrue(report.focus_recommendations)
        rec = report.focus_recommendations[0]
        self.assertIn("25-minute uninterrupted", rec.text)
        self.assertIn("18 context switches", rec.evidence_ref)

    def test_research_heavy_day_recommends_writing_summary(self) -> None:
        snap = _snapshot(
            active=1200.0,
            productive=1200.0,
            categories={"research": 1200.0},
        )
        learning = LearningReport(
            summary_date=TODAY,
            total_learning_seconds=1200.0,
            research_seconds=1200.0,
            subject_durations={"Transformers": 900.0, "RAG": 300.0},
            has_data=True,
        )
        report = build_coach_report(snap, learning=learning)
        self.assertTrue(
            any("short summary" in item.text.lower() for item in report.learning_recommendations)
        )

    def test_enhance_coach_with_ai_handles_valid_json_and_errors(self) -> None:
        base = build_coach_report(
            _snapshot(active=1800.0, productive=1800.0, categories={"coding": 1800.0})
        )
        ok_payload = json.dumps(
            {
                "daily_summary": "Steady coding progress today.",
                "focus_recommendation": "Protect another 30-minute block tomorrow.",
                "learning_recommendation": "",
                "next_action": "Write down the next task before closing your editor.",
            }
        )
        mgr = _FakeProviderManager(text=ok_payload)
        enhanced = enhance_coach_with_ai(
            base,
            mgr,  # type: ignore[arg-type]
            "qwen3:0.6b",
            aggregate_metrics={"active_seconds": 1800, "coding_seconds": 1800},
        )
        self.assertEqual(enhanced.generated_by, "hybrid_ai")
        self.assertEqual(enhanced.daily_summary, "Steady coding progress today.")
        self.assertTrue(any(item.basis == "AI" for item in enhanced.focus_recommendations))
        self.assertTrue(any(item.basis == "AI" for item in enhanced.suggested_next_actions))
        self.assertNotIn("ocr", mgr.requests[0].user_prompt.lower())

        for err in (
            PrivacyPolicyError("blocked"),
            ProviderUnavailableError("offline"),
        ):
            fail_mgr = _FakeProviderManager(error=err)
            fallback = enhance_coach_with_ai(
                base,
                fail_mgr,  # type: ignore[arg-type]
                "qwen3:0.6b",
                aggregate_metrics={"active_seconds": 1800},
            )
            self.assertEqual(fallback, base)

        bad_mgr = _FakeProviderManager(text="not json at all")
        fallback_bad = enhance_coach_with_ai(
            base,
            bad_mgr,  # type: ignore[arg-type]
            "qwen3:0.6b",
            aggregate_metrics={"active_seconds": 1800},
        )
        self.assertEqual(fallback_bad, base)

    def test_dashboard_insights_and_rich_timeline_never_leak_ocr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ActivityStore(Path(tmp) / "activity.sqlite3")
            store.initialize()
            secret_ocr = "TOP_SECRET_BANK_ACCOUNT_99999"
            store.add_observation(
                ActivityObservation(
                    observed_at=datetime(2026, 4, 20, 9, 0, tzinfo=UTC),
                    application="Edge",
                    process_name="msedge.exe",
                    window_title="Private Title Should Not Leak",
                    ocr_text=secret_ocr,
                    activity_category="unknown",
                    confidence=0.2,
                    duration_seconds=1500.0,
                    classification_source="rules",
                    classification_reason="Insufficient context to classify confidently.",
                    classification_evidence=("app=msedge.exe",),
                )
            )
            data = DashboardData(store)
            timeline = data.rich_timeline(TODAY)
            self.assertEqual(len(timeline), 1)
            entry = timeline[0]
            self.assertEqual(entry.source_label, "Rule-based")
            self.assertEqual(entry.reason, "Insufficient context to classify confidently.")
            self.assertEqual(entry.evidence, "app=msedge.exe")
            self.assertNotIn(secret_ocr, str(entry))
            self.assertNotIn("Private Title", str(entry))

            snap = data.snapshot(TODAY)
            analytics = data.get_analytics_for_date(TODAY)
            trend = data.seven_day_trend(TODAY)
            insights = data.build_insights(snap, analytics, trend)
            self.assertTrue(insights)
            combined = " ".join(i.title for i in insights)
            self.assertNotIn("Unknown led your active time", combined)
            self.assertNotIn(secret_ocr, combined)

    def test_summary_persists_learning_breakdown_and_prompt_includes_it(self) -> None:
        obs = [
            ActivityObservation(
                observed_at=datetime(2026, 4, 20, 10, 0, tzinfo=UTC),
                application="Edge",
                process_name="msedge.exe",
                window_title="",
                ocr_text=None,
                activity_category="learning",
                confidence=0.9,
                duration_seconds=1200.0,
                secondary_category="educational_video",
                learning_mode="passive",
                topic="Python",
                classification_source="context",
                classification_evidence=("domain=youtube.com",),
            )
        ]
        summary = build_daily_summary(
            TODAY,
            obs,
            datetime(2026, 4, 20, 23, 0, tzinfo=UTC),
        )
        lb = summary.payload.get("learning_breakdown")
        self.assertIsInstance(lb, dict)
        assert isinstance(lb, dict)
        self.assertEqual(lb["passive_seconds"], 1200.0)
        system, user = SummaryPrompt.build(
            TODAY,
            summary.total_active_usage_seconds,
            summary.total_idle_seconds,
            summary.category_durations_seconds,
            learning_breakdown=lb,
        )
        self.assertIn("learning_breakdown", user)
        self.assertIn("Unknown led your active time", system)


if __name__ == "__main__":
    unittest.main()
