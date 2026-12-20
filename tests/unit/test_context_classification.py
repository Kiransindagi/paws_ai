"""Unit tests for the hierarchical 4-stage context-aware activity classifier."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from paws_ai.core.taxonomy import ActivityCategory, classify_productivity
from paws_ai.intelligence.classification.classifier import (
    ActivityClassifier,
    InvalidClassification,
    strip_thinking_blocks,
)
from paws_ai.intelligence.models import (
    ClassificationSource,
    ClassifiedObservation,
)
from paws_ai.monitoring.models import ActivityObservation


def _obs(
    *,
    app: str = "msedge.exe",
    title: str = "",
    ocr: str | None = None,
    idle: bool = False,
    suppressed: bool = False,
    screen_changed: bool = True,
    offset_seconds: float = 0.0,
) -> ActivityObservation:
    base = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    return ActivityObservation(
        observed_at=base + timedelta(seconds=offset_seconds),
        application=app,
        process_name=app,
        window_title=title,
        ocr_text=ocr,
        duration_seconds=30.0,
        is_idle=idle,
        screen_changed=screen_changed,
        ocr_suppressed_sensitive=suppressed,
    )


class ContextAwareClassificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.classifier = ActivityClassifier()

    def test_youtube_learning_vs_entertainment_vs_bare(self) -> None:
        edu = self.classifier.classify_rules(
            _obs(title="Python for Beginners - Full Course - YouTube - Microsoft Edge")
        )
        self.assertIs(edu.category, ActivityCategory.LEARNING)
        self.assertEqual(edu.secondary_category, "educational_video")
        self.assertEqual(edu.learning_mode, "passive")
        self.assertEqual(edu.topic, "Python")

        ent = self.classifier.classify_rules(
            _obs(title="Funny Movie Scenes Compilation - YouTube - Microsoft Edge")
        )
        self.assertIs(ent.category, ActivityCategory.ENTERTAINMENT)

        bare = self.classifier.classify_rules(_obs(title="YouTube - Microsoft Edge"))
        self.assertIs(bare.category, ActivityCategory.UNKNOWN)

    def test_browser_research_paper_and_documentation(self) -> None:
        paper = self.classifier.classify_rules(
            _obs(
                app="chrome.exe",
                title="Attention Is All You Need - arXiv - Google Chrome",
            )
        )
        self.assertIs(paper.category, ActivityCategory.RESEARCH)
        self.assertEqual(paper.secondary_category, "reading")
        self.assertEqual(paper.learning_mode, "research")

        docs = self.classifier.classify_rules(
            _obs(
                app="msedge.exe",
                title="asyncio — Python Documentation - docs.python.org",
            )
        )
        self.assertIs(docs.category, ActivityCategory.READING)
        self.assertEqual(docs.secondary_category, "documentation")
        self.assertEqual(docs.learning_mode, "research")

    def test_terminal_debugging_coding_and_bare_shell(self) -> None:
        dbg = self.classifier.classify_rules(
            _obs(
                app="WindowsTerminal.exe",
                title="PowerShell",
                ocr="pytest -q tests/unit\nAssertionError: expected 1 got 2",
            )
        )
        self.assertIs(dbg.category, ActivityCategory.DEBUGGING)
        self.assertEqual(dbg.learning_mode, "active")

        coding = self.classifier.classify_rules(
            _obs(
                app="WindowsTerminal.exe",
                title="PowerShell",
                ocr="git status\nruff check src tests\nmypy src/paws_ai",
            )
        )
        self.assertIs(coding.category, ActivityCategory.CODING)
        self.assertEqual(coding.learning_mode, "applied")

        bare = self.classifier.classify_rules(
            _obs(app="WindowsTerminal.exe", title="PowerShell", ocr=None)
        )
        self.assertIs(bare.category, ActivityCategory.UNKNOWN)

    def test_ide_requires_context_and_supports_antigravity_and_vscode(self) -> None:
        coding = self.classifier.classify_rules(
            _obs(app="Antigravity IDE.exe", title="service.py - PAWS AI - Antigravity IDE")
        )
        self.assertIs(coding.category, ActivityCategory.CODING)
        self.assertEqual(coding.learning_mode, "applied")

        writing = self.classifier.classify_rules(
            _obs(app="Code.exe", title="README.md - Visual Studio Code")
        )
        self.assertIs(writing.category, ActivityCategory.WRITING)

        bare_splash = self.classifier.classify_rules(
            _obs(app="Antigravity IDE.exe", title="Antigravity IDE")
        )
        self.assertIs(bare_splash.category, ActivityCategory.UNKNOWN)

    def test_chatgpt_assisted_learning_and_bare_app(self) -> None:
        learn = self.classifier.classify_rules(
            _obs(
                app="ChatGPT Classic.exe",
                title="Understanding neural networks and backpropagation",
            )
        )
        self.assertIs(learn.category, ActivityCategory.LEARNING)
        self.assertEqual(learn.secondary_category, "ai_assisted_learning")
        self.assertEqual(learn.learning_mode, "active")

        bare = self.classifier.classify_rules(_obs(app="ChatGPT Classic.exe", title="ChatGPT"))
        self.assertIs(bare.category, ActivityCategory.UNKNOWN)

    def test_idle_is_explicit_category_not_unknown(self) -> None:
        res = self.classifier.classify_rules(_obs(app="Antigravity IDE.exe", idle=True))
        self.assertIs(res.category, ActivityCategory.IDLE)
        self.assertEqual(classify_productivity("idle"), "neutral")

    def test_sensitive_ocr_never_used_or_persisted_in_evidence(self) -> None:
        secret = "sk-secretvalue1234567890"
        res = self.classifier.classify_rules(
            _obs(
                app="WindowsTerminal.exe",
                title="PowerShell",
                ocr=f"pytest failed with {secret}",
                suppressed=True,
            )
        )
        self.assertIs(res.category, ActivityCategory.UNKNOWN)
        self.assertNotIn(secret, res.reason)
        self.assertTrue(all(secret not in item for item in res.evidence))

    def test_raw_ocr_never_leaked_into_contextual_evidence(self) -> None:
        res = self.classifier.classify_rules(
            _obs(
                app="WindowsTerminal.exe",
                title="PowerShell",
                ocr="pytest failed on private_client_alpha_assertion",
            )
        )
        self.assertIs(res.category, ActivityCategory.DEBUGGING)
        self.assertNotIn("private_client_alpha", res.reason)
        self.assertTrue(all("private_client_alpha" not in e for e in res.evidence))

    def test_context_continuity_preserves_prior_on_unchanged_screen(self) -> None:
        first_obs = _obs(
            app="msedge.exe",
            title="Python for Beginners - Full Course - YouTube - Microsoft Edge",
            offset_seconds=0.0,
        )
        first_cls = self.classifier.classify_rules(first_obs)
        second_obs = _obs(
            app="msedge.exe",
            title="YouTube - Microsoft Edge",
            screen_changed=False,
            offset_seconds=90.0,
        )
        second_cls = self.classifier.classify_rules(
            second_obs,
            previous=ClassifiedObservation(first_obs, first_cls),
        )
        self.assertIs(second_cls.category, ActivityCategory.LEARNING)
        self.assertIs(second_cls.source, ClassificationSource.CONTEXT)
        self.assertEqual(second_cls.learning_mode, "passive")

    def test_model_response_supports_optional_fields_and_cloud_source(self) -> None:
        obs = _obs(app="msedge.exe", title="Transformer intuition - YouTube")
        parsed = self.classifier.from_model_response(
            {
                "activity": "learning",
                "confidence": 0.88,
                "evidence_fields": ["window_title"],
                "secondary_category": "educational_video",
                "learning_mode": "passive",
                "topic": "Neural Networks",
                "reason": "Educational video title on transformers.",
            },
            obs,
            confidence_threshold=0.70,
            source=ClassificationSource.CLOUD_MODEL,
        )
        self.assertIs(parsed.category, ActivityCategory.LEARNING)
        self.assertIs(parsed.source, ClassificationSource.CLOUD_MODEL)
        self.assertEqual(parsed.secondary_category, "educational_video")
        self.assertEqual(parsed.learning_mode, "passive")
        self.assertEqual(parsed.topic, "Neural Networks")

        with self.assertRaises(InvalidClassification):
            self.classifier.from_model_response(
                {
                    "activity": "coding",
                    "confidence": 0.9,
                    "evidence_fields": ["window_title"],
                    "rogue_key": "nope",
                },
                obs,
                confidence_threshold=0.70,
            )

    def test_strip_thinking_blocks(self) -> None:
        raw = '<think>Analyzing title...</think>\n{"activity":"coding"}'
        self.assertEqual(strip_thinking_blocks(raw), '{"activity":"coding"}')

    def test_social_media_communication_and_meetings(self) -> None:
        social = self.classifier.classify_rules(
            _obs(app="msedge.exe", title="Home / X - Twitter - Microsoft Edge")
        )
        self.assertIs(social.category, ActivityCategory.SOCIAL_MEDIA)

        comm = self.classifier.classify_rules(
            _obs(app="Outlook.exe", title="Inbox - Mail - Outlook")
        )
        self.assertIs(comm.category, ActivityCategory.COMMUNICATION)

        meeting = self.classifier.classify_rules(
            _obs(app="Zoom.exe", title="Zoom Meeting - Weekly Standup")
        )
        self.assertIs(meeting.category, ActivityCategory.MEETINGS)


if __name__ == "__main__":
    unittest.main()
