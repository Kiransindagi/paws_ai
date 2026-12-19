import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

from paws_ai.intelligence.provider import InferenceResponse, LocalAIError, LocalAIProvider
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.summary import (
    RECOMMENDATION_KEYS,
    SummaryPrompt,
    build_summary_with_optional_ai,
    validate_recommendations,
)
from paws_ai.monitoring.models import ActivityObservation

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _observation(title: str, category: str, idle: bool = False) -> ActivityObservation:
    return ActivityObservation(
        observed_at=NOW,
        application="app.exe",
        process_name="app.exe",
        window_title=title,
        ocr_text="SECRET OCR TEXT",
        activity_category=category,
        confidence=0.9,
        duration_seconds=60.0,
        is_idle=idle,
    )


class SummaryPromptPrivacyTests(unittest.TestCase):
    def test_prompt_contains_only_aggregate_numbers_and_categories(self) -> None:
        system, user = SummaryPrompt.build(
            date(2026, 12, 15), 600.0, 60.0, {"coding": 600.0}
        )
        combined = system + user
        self.assertNotIn("SECRET OCR TEXT", combined)
        self.assertNotIn("app.exe", combined)
        self.assertIn('"coding":600.0', user)
        self.assertIn("exactly these keys", system)


class RecommendationValidationTests(unittest.TestCase):
    def test_valid_payload_is_cleaned_and_bounded(self) -> None:
        raw = {key: ["  one   line  ", "", "two"] for key in RECOMMENDATION_KEYS}
        cleaned = validate_recommendations(raw)
        self.assertEqual(cleaned["achievements"], ["one line", "two"])

    def test_missing_or_extra_keys_are_rejected(self) -> None:
        with self.assertRaises(LocalAIError):
            validate_recommendations({"achievements": []})
        raw = {key: [] for key in RECOMMENDATION_KEYS}
        raw["extra"] = []
        with self.assertRaises(LocalAIError):
            validate_recommendations(raw)

    def test_non_string_items_are_rejected(self) -> None:
        raw = {key: [] for key in RECOMMENDATION_KEYS}
        raw["achievements"] = [{"x": 1}]
        with self.assertRaises(LocalAIError):
            validate_recommendations(raw)


class AISummaryGeneratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.observations = [
            _observation("Editor", "coding"),
            _observation("Idle", "unknown", idle=True),
        ]

    def test_disabled_ai_keeps_local_aggregate_and_marks_status(self) -> None:
        provider = MagicMock()
        generate = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=False)
        )
        summary = generate(date(2026, 12, 15), self.observations, NOW)
        provider.chat_json.assert_not_called()
        self.assertEqual(summary.payload["ai_summary_status"], "disabled")
        self.assertEqual(summary.payload["achievements"], [])

    def test_runtime_error_propagates_so_maintenance_keeps_detail(self) -> None:
        provider = MagicMock()
        provider.chat_json.side_effect = LocalAIError("offline")
        generate = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=True)
        )
        with self.assertRaises(LocalAIError):
            generate(date(2026, 12, 15), self.observations, NOW)

    def test_valid_response_is_stored_with_model_name(self) -> None:
        provider = MagicMock()
        result = {key: ["item"] for key in RECOMMENDATION_KEYS}
        provider.chat_json.return_value = InferenceResponse(result, 0.1)
        generate = build_summary_with_optional_ai(
            provider, lambda: LocalAISettings(local_ai_enabled=True)
        )
        summary = generate(date(2026, 12, 15), self.observations, NOW)
        self.assertEqual(summary.payload["ai_summary_status"], "generated")
        self.assertEqual(summary.payload["ai_summary_model"], "qwen3:8b")
        self.assertEqual(summary.payload["improvement_suggestions"], ["item"])

    def test_preferences_are_read_at_each_summary(self) -> None:
        provider = MagicMock()
        result = {key: ["item"] for key in RECOMMENDATION_KEYS}
        provider.chat_json.return_value = InferenceResponse(result, 0.1)
        state = {"enabled": False}
        generate = build_summary_with_optional_ai(
            provider,
            lambda: LocalAISettings(local_ai_enabled=state["enabled"]),
        )
        first = generate(date(2026, 12, 15), self.observations, NOW)
        state["enabled"] = True
        second = generate(date(2026, 12, 15), self.observations, NOW)
        self.assertEqual(first.payload["ai_summary_status"], "disabled")
        self.assertEqual(second.payload["ai_summary_status"], "generated")


class LiveOllamaSummaryTests(unittest.TestCase):
    """Runs only when a local Ollama runtime answers on loopback."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.provider = LocalAIProvider()
        cls.status = cls.provider.check_runtime()
        if not cls.status.available:
            raise unittest.SkipTest(f"Ollama not available: {cls.status.error}")

    def test_live_summary_returns_schema_valid_recommendations(self) -> None:
        names = [model.name for model in self.status.models]
        model = next((n for n in ("qwen3:8b", "qwen3:0.6b") if n in names), None)
        if model is None:
            self.skipTest("No supported local summary model is installed.")
        observations = [_observation("Editor", "coding")]
        generate = build_summary_with_optional_ai(
            self.provider,
            lambda: LocalAISettings(local_ai_enabled=True, model_name=model),
        )
        summary = generate(date(2026, 12, 15), observations, NOW)
        self.assertEqual(summary.payload["ai_summary_status"], "generated")
        for key in RECOMMENDATION_KEYS:
            self.assertIsInstance(summary.payload[key], list)



if __name__ == "__main__":
    unittest.main()
