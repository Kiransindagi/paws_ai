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

    def test_real_world_patterns_are_classified_with_clean_labels(self) -> None:
        cases = [
            (
                _obs(app="PAWS AI", title="PAWS AI — Productivity Dashboard"),
                ActivityCategory.ADMINISTRATION,
                "PAWS AI — Productivity dashboard",
            ),
            (
                _obs(
                    app="chrome.exe",
                    title="Mumbai Tech Internship Search - Google Gemini - Google Chrome",
                ),
                ActivityCategory.JOB_SEARCH,
                "Gemini — Job search",
            ),
            (
                _obs(
                    app="chrome.exe",
                    title="jobs in mumbai - YouTube - Google Chrome",
                ),
                ActivityCategory.JOB_SEARCH,
                "YouTube — Job search",
            ),
            (
                _obs(app="chrome.exe", title="Google Maps - Google Chrome"),
                ActivityCategory.BROWSING,
                "Google Maps — Navigation",
            ),
            (
                _obs(app="chrome.exe", title="Mumbai Startup Map - Google Chrome"),
                ActivityCategory.RESEARCH,
                "Web — Market research",
            ),
            (
                _obs(
                    app="chrome.exe",
                    title="EatClub | India's Highest Rated Food Delivery App - Google Chrome",
                ),
                ActivityCategory.BROWSING,
                "EatClub — Shopping & delivery",
            ),
            (
                _obs(
                    app="chrome.exe",
                    title="2787+ 1 BHK for Rent Near IIT Bombay - Google Chrome",
                ),
                ActivityCategory.BROWSING,
                "Web — Property search",
            ),
            (
                _obs(
                    app="chrome.exe",
                    title="Wingify | Digital Experience Optimization - Google Chrome",
                ),
                ActivityCategory.BROWSING,
                "Web — Browsing",
            ),
            (
                _obs(app="chrome.exe", title="Sunday Evening Vlog Recap - YouTube - Google Chrome"),
                ActivityCategory.ENTERTAINMENT,
                "YouTube — Entertainment",
            ),
            (
                _obs(app="chrome.exe", title="Random Clips 2026 - YouTube - Google Chrome"),
                ActivityCategory.ENTERTAINMENT,
                "YouTube — Video",
            ),
            (
                _obs(app="ChatGPT Classic.exe", title="Weekend trip itinerary planning"),
                ActivityCategory.RESEARCH,
                "ChatGPT — AI research",
            ),
            (
                _obs(app="vlc.exe", title="Planet Earth II - VLC media player"),
                ActivityCategory.ENTERTAINMENT,
                "vlc.exe — Media",
            ),
            (
                _obs(app="Acrobat.exe", title="Annual Report.pdf - Adobe Acrobat"),
                ActivityCategory.READING,
                "Acrobat.exe — Document reading",
            ),
            (
                _obs(app="excel.exe", title="Q4 Budget.xlsx - Excel"),
                ActivityCategory.DATA_ANALYSIS,
                "excel.exe — Spreadsheets",
            ),
        ]
        for obs, expected_cat, expected_label in cases:
            with self.subTest(title=obs.window_title):
                res = self.classifier.classify_rules(obs)
                self.assertIs(res.category, expected_cat)
                self.assertEqual(res.activity_label, expected_label)
                # Ensure raw unique tokens from titles aren't leaked into labels/reasons
                if "Wingify" in obs.window_title:
                    self.assertNotIn("Wingify", res.activity_label)
                    self.assertNotIn("Wingify", res.reason)
                if "2787+" in obs.window_title:
                    self.assertNotIn("2787+", res.activity_label)

    def test_bare_titles_remain_unknown(self) -> None:
        bare_cases = [
            _obs(app="msedge.exe", title="YouTube - Microsoft Edge"),
            _obs(app="msedge.exe", title="New Tab - Microsoft Edge"),
            _obs(app="chrome.exe", title=""),
            _obs(app="ChatGPT Classic.exe", title="ChatGPT"),
            _obs(app="ChatGPT Classic.exe", title="Gemini"),
            _obs(app="WindowsTerminal.exe", title="PowerShell", ocr=None),
        ]
        for obs in bare_cases:
            with self.subTest(app=obs.application, title=obs.window_title):
                res = self.classifier.classify_rules(obs)
                self.assertIs(res.category, ActivityCategory.UNKNOWN)

    def test_model_response_populates_domain_and_privacy_safe_label(self) -> None:
        obs = _obs(
            app="chrome.exe",
            title="Secret Private Doc Title - docs.google.com - Google Chrome",
        )
        parsed = self.classifier.from_model_response(
            {
                "activity": "writing",
                "confidence": 0.9,
                "evidence_fields": ["window_title"],
                "topic": "Technical Spec",
                "reason": "Editing a document.",
            },
            obs,
            confidence_threshold=0.70,
        )
        self.assertEqual(parsed.domain, "docs.google.com")
        self.assertEqual(parsed.activity_label, "Google Docs — Technical Spec")
        self.assertNotIn("Secret Private Doc Title", parsed.activity_label)


if __name__ == "__main__":
    unittest.main()
