import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from paws_ai.intelligence.providers.ollama import InferenceResponse, LocalAIError
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.summaries.builder import (
    RECOMMENDATION_KEYS,
    build_summary_with_optional_ai,
)
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore
from paws_ai.storage.retention import RetentionManager, SummaryGenerationError

# A fixed past local day, well outside the 24-hour detail window.
PAST_DAY = date(2026, 12, 10)


def _past_local_time(hour: int) -> datetime:
    local_tz = datetime.now().astimezone().tzinfo
    return datetime(PAST_DAY.year, PAST_DAY.month, PAST_DAY.day, hour, 0, tzinfo=local_tz)


def _observation(hour: int, category: str = "coding") -> ActivityObservation:
    return ActivityObservation(
        observed_at=_past_local_time(hour),
        application="editor.exe",
        process_name="editor.exe",
        window_title="SECRET WINDOW TITLE",
        ocr_text="SECRET OCR TEXT",
        activity_category=category,
        confidence=0.9,
        duration_seconds=60.0,
    )


class RetentionEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.path)
        self.store.initialize()
        for hour in (9, 10, 11):
            self.store.add_observation(_observation(hour))
        self.now = _past_local_time(23) + timedelta(days=2)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _observation_count(self) -> int:
        # sqlite3's context manager commits but does not close the connection,
        # which keeps the file locked on Windows; close it explicitly.
        connection = sqlite3.connect(self.path)
        try:
            return connection.execute(
                "SELECT COUNT(*) FROM activity_observations"
            ).fetchone()[0]
        finally:
            connection.close()

    def _stored_payload(self) -> dict[str, object] | None:
        return self.store.get_summary(PAST_DAY)

    def test_successful_ai_summary_is_committed_before_detail_is_deleted(self) -> None:
        provider = MagicMock()
        provider.chat_json.return_value = InferenceResponse(
            {key: ["stored item"] for key in RECOMMENDATION_KEYS}, 0.1
        )
        generator = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=True)
        )
        manager = RetentionManager(self.store, summary_generator=generator)

        report = manager.run(self.now)

        payload = self._stored_payload()
        self.assertIsNotNone(payload, "AI summary was not committed to SQLite")
        assert payload is not None
        self.assertEqual(payload["ai_summary_status"], "generated")
        self.assertEqual(payload["achievements"], ["stored item"])
        self.assertEqual(report.summaries_created, 1)
        self.assertEqual(report.observations_deleted, 3)
        self.assertEqual(self._observation_count(), 0)

    def test_ollama_failure_keeps_unsummarized_observations(self) -> None:
        provider = MagicMock()
        provider.chat_json.side_effect = LocalAIError("Ollama offline")
        generator = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=True)
        )
        manager = RetentionManager(self.store, summary_generator=generator)

        with self.assertRaises(SummaryGenerationError):
            manager.run(self.now)

        self.assertIsNone(self._stored_payload(), "a failed day must not commit a summary")
        self.assertEqual(
            self._observation_count(),
            3,
            "observations were deleted without a committed summary",
        )

    def test_failure_then_recovery_summarizes_and_then_deletes(self) -> None:
        provider = MagicMock()
        provider.chat_json.side_effect = [
            LocalAIError("Ollama offline"),
            InferenceResponse(
                {key: ["recovered"] for key in RECOMMENDATION_KEYS}, 0.1
            ),
        ]
        generator = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=True)
        )
        manager = RetentionManager(self.store, summary_generator=generator)

        with self.assertRaises(SummaryGenerationError):
            manager.run(self.now)
        self.assertEqual(self._observation_count(), 3)

        # The failed job is retried after its one-hour backoff.
        later = self.now + timedelta(hours=2)
        report = manager.run(later)

        payload = self._stored_payload()
        assert payload is not None
        self.assertEqual(payload["ai_summary_status"], "generated")
        self.assertEqual(payload["achievements"], ["recovered"])
        self.assertEqual(report.observations_deleted, 3)
        self.assertEqual(self._observation_count(), 0)

    def test_disabled_ai_still_commits_local_aggregate_and_deletes_detail(self) -> None:
        provider = MagicMock()
        generator = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=False)
        )
        manager = RetentionManager(self.store, summary_generator=generator)

        manager.run(self.now)

        provider.chat_json.assert_not_called()
        payload = self._stored_payload()
        assert payload is not None
        self.assertEqual(payload["ai_summary_status"], "disabled")
        self.assertEqual(self._observation_count(), 0)


if __name__ == "__main__":
    unittest.main()
