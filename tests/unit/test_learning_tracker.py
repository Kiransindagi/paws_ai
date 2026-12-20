"""Unit tests for the deterministic LearningTracker and learning mode inference."""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from paws_ai.intelligence.learning import (
    LearningTracker,
    compute_learning_breakdown,
    infer_learning_mode,
)
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore, DailySummary

TODAY = date(2026, 4, 20)


def _obs(
    minute: int,
    *,
    day: date = TODAY,
    app: str = "Browser",
    process_name: str = "msedge.exe",
    category: str = "learning",
    duration: float = 600.0,
    secondary_category: str = "",
    learning_mode: str = "",
    topic: str = "",
    evidence: tuple[str, ...] = (),
    source: str = "context",
    is_idle: bool = False,
) -> ActivityObservation:
    ts = datetime(day.year, day.month, day.day, 10, minute, tzinfo=UTC)
    return ActivityObservation(
        observed_at=ts,
        application=app,
        process_name=process_name,
        window_title="",
        ocr_text=None,
        activity_category=category,
        confidence=0.85,
        ocr_confidence=0.0,
        duration_seconds=duration,
        is_idle=is_idle,
        classification_source=source,
        classification_evidence=evidence,
        secondary_category=secondary_category,
        learning_mode=learning_mode,
        topic=topic,
    )


class LearningTrackerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.db_path)
        self.store.initialize()
        self.tracker = LearningTracker(self.store)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_empty_day_returns_no_data_and_no_ratio(self) -> None:
        report = self.tracker.daily_report(TODAY)
        self.assertFalse(report.has_data)
        self.assertEqual(report.total_learning_seconds, 0.0)
        self.assertIsNone(report.learning_to_implementation_ratio)
        self.assertEqual(report.subject_durations, {})
        self.assertEqual(report.subject_switches, 0)
        self.assertEqual(report.daily_active_days_last_7, 0)
        self.assertEqual(report.weekly_consistency_ratio, 0.0)
        self.assertEqual(report.timeline, [])

    def test_bare_executables_without_evidence_are_not_counted_as_learning(self) -> None:
        bare_code = _obs(
            0,
            app="Code",
            process_name="Code.exe",
            category="coding",
            evidence=(),
            topic="",
            secondary_category="",
        )
        bare_edge = _obs(
            5,
            app="Edge",
            process_name="msedge.exe",
            category="browsing",
            evidence=(),
            topic="",
        )
        bare_term = _obs(
            10,
            app="Terminal",
            process_name="WindowsTerminal.exe",
            category="unknown",
            evidence=(),
        )
        idle_obs = _obs(15, category="idle", learning_mode="passive", is_idle=True)

        self.assertIsNone(infer_learning_mode(bare_code))
        self.assertIsNone(infer_learning_mode(bare_edge))
        self.assertIsNone(infer_learning_mode(bare_term))
        self.assertIsNone(infer_learning_mode(idle_obs))

        for item in (bare_code, bare_edge, bare_term, idle_obs):
            self.store.add_observation(item)

        report = self.tracker.daily_report(TODAY)
        self.assertFalse(report.has_data)
        self.assertEqual(report.total_learning_seconds, 0.0)

    def test_modes_subjects_switching_and_ratio(self) -> None:
        observations = [
            _obs(
                0,
                app="Edge",
                category="learning",
                duration=1200.0,
                secondary_category="educational_video",
                learning_mode="passive",
                topic="Python",
                evidence=("domain=youtube.com", "signal=tutorial"),
            ),
            _obs(
                20,
                app="Edge",
                category="learning",
                duration=600.0,
                secondary_category="ai_assisted_learning",
                topic="Machine Learning",
                evidence=("domain=chatgpt.com", "signal=learning"),
            ),
            _obs(
                30,
                app="Code",
                process_name="Code.exe",
                category="coding",
                duration=1800.0,
                topic="Python",
                evidence=("ext=.py", "signal=source_code"),
            ),
            _obs(
                45,
                app="Edge",
                category="research",
                duration=900.0,
                secondary_category="research_paper",
                topic="Transformers",
                evidence=("domain=arxiv.org",),
            ),
        ]
        for item in observations:
            self.store.add_observation(item)

        report = self.tracker.daily_report(TODAY)
        self.assertTrue(report.has_data)
        self.assertEqual(report.passive_seconds, 1200.0)
        self.assertEqual(report.active_seconds, 600.0)
        self.assertEqual(report.applied_seconds, 1800.0)
        self.assertEqual(report.research_seconds, 900.0)
        self.assertEqual(report.total_learning_seconds, 4500.0)
        # (active 600 + applied 1800) / passive 1200 = 2.0
        self.assertEqual(report.learning_to_implementation_ratio, 2.0)
        self.assertEqual(
            report.subject_durations,
            {"Python": 3000.0, "Transformers": 900.0, "Machine Learning": 600.0},
        )
        # Python -> Machine Learning -> Python -> Transformers = 3 switches
        self.assertEqual(report.subject_switches, 3)
        self.assertEqual(len(report.timeline), 4)
        self.assertEqual(report.timeline[0].learning_mode, "passive")
        self.assertEqual(report.timeline[1].learning_mode, "active")
        self.assertEqual(report.timeline[2].learning_mode, "applied")
        self.assertEqual(report.timeline[3].learning_mode, "research")

    def test_passive_only_ratio_is_zero(self) -> None:
        self.store.add_observation(
            _obs(
                0,
                category="learning",
                duration=900.0,
                secondary_category="educational_video",
                learning_mode="passive",
                topic="SQL",
            )
        )
        report = self.tracker.daily_report(TODAY)
        self.assertEqual(report.learning_to_implementation_ratio, 0.0)

    def test_applied_only_ratio_is_none(self) -> None:
        self.store.add_observation(
            _obs(
                0,
                app="Code",
                process_name="Code.exe",
                category="coding",
                duration=900.0,
                evidence=("ext=.py",),
                topic="PAWS AI",
            )
        )
        report = self.tracker.daily_report(TODAY)
        self.assertEqual(report.applied_seconds, 900.0)
        self.assertIsNone(report.learning_to_implementation_ratio)

    def test_weekly_consistency_combines_observations_and_summaries(self) -> None:
        self.store.add_observation(
            _obs(
                0,
                day=TODAY,
                category="learning",
                duration=600.0,
                learning_mode="passive",
                topic="Python",
            )
        )
        two_days_ago = TODAY - timedelta(days=2)
        self.store.commit_daily_summary(
            DailySummary(
                summary_date=two_days_ago,
                generated_at=datetime(2026, 4, 18, 23, 0, tzinfo=UTC),
                total_active_usage_seconds=1800.0,
                total_idle_seconds=0.0,
                category_durations_seconds={"learning": 1200.0, "research": 600.0},
                observation_count=3,
                payload={
                    "category_durations_seconds": {"learning": 1200.0, "research": 600.0},
                    "learning_breakdown": {
                        "passive_seconds": 600.0,
                        "active_seconds": 300.0,
                        "applied_seconds": 300.0,
                        "research_seconds": 600.0,
                        "total_learning_seconds": 1800.0,
                    },
                },
            )
        )
        four_days_ago = TODAY - timedelta(days=4)
        self.store.commit_daily_summary(
            DailySummary(
                summary_date=four_days_ago,
                generated_at=datetime(2026, 4, 16, 23, 0, tzinfo=UTC),
                total_active_usage_seconds=900.0,
                total_idle_seconds=0.0,
                category_durations_seconds={"research": 900.0},
                observation_count=2,
                payload={"category_durations_seconds": {"research": 900.0}},
            )
        )

        # Verify historical summary with learning_breakdown
        hist = self.tracker.daily_report(two_days_ago, include_weekly=False)
        self.assertTrue(hist.has_data)
        self.assertEqual(hist.passive_seconds, 600.0)
        self.assertEqual(hist.active_seconds, 300.0)
        self.assertEqual(hist.applied_seconds, 300.0)
        self.assertEqual(hist.research_seconds, 600.0)
        self.assertEqual(hist.learning_to_implementation_ratio, 1.0)

        # Verify legacy historical summary fallback (no learning_breakdown key)
        legacy = self.tracker.daily_report(four_days_ago, include_weekly=False)
        self.assertTrue(legacy.has_data)
        self.assertEqual(legacy.research_seconds, 900.0)

        report = self.tracker.daily_report(TODAY)
        self.assertEqual(report.daily_active_days_last_7, 3)
        self.assertEqual(report.weekly_consistency_ratio, round(3 / 7.0, 2))
        self.assertEqual(self.tracker.weekly_consistency(TODAY), (3, round(3 / 7.0, 2)))

    def test_compute_learning_breakdown_helper(self) -> None:
        obs_list = [
            _obs(0, category="learning", duration=300.0, learning_mode="passive"),
            _obs(5, category="debugging", duration=200.0, evidence=("signal=pytest",)),
            _obs(10, category="research", duration=400.0, evidence=("domain=arxiv.org",)),
        ]
        breakdown = compute_learning_breakdown(obs_list)
        self.assertEqual(breakdown["passive_seconds"], 300.0)
        self.assertEqual(breakdown["active_seconds"], 200.0)
        self.assertEqual(breakdown["applied_seconds"], 0.0)
        self.assertEqual(breakdown["research_seconds"], 400.0)
        self.assertEqual(breakdown["total_learning_seconds"], 900.0)


if __name__ == "__main__":
    unittest.main()
