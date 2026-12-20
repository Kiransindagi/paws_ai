"""Comprehensive 20-scenario integration tests for real-time activity intelligence.

Covers application identity resolution, built-in browser/screen context detection
(Windows UI Automation, window-title fallback, OCR domain extraction), nuanced
website classification, webmail OCR suppression, privacy exclusions, schema v5
migration, async live dashboard updates, provider failure/recovery, and clean
shutdown.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from paws_ai.core.config import Settings
from paws_ai.core.taxonomy import ActivityCategory
from paws_ai.dashboard.data import DashboardData
from paws_ai.dashboard.goals import DailyGoalStore
from paws_ai.dashboard.window import DashboardWindow
from paws_ai.intelligence.classification.classifier import ActivityClassifier
from paws_ai.intelligence.models import InferenceStatus
from paws_ai.intelligence.providers.reliability import (
    BANNER_AI_RESTORED,
    BANNER_AI_UNAVAILABLE,
)
from paws_ai.intelligence.summaries.builder import build_daily_summary
from paws_ai.monitoring.browser.detector import BrowserContextDetector
from paws_ai.monitoring.browser.uia import WindowsUIABrowserReader
from paws_ai.monitoring.capture.app_identity import resolve_application_identity
from paws_ai.monitoring.capture.windows import WindowsForegroundWindowProvider
from paws_ai.monitoring.models import (
    ActivityObservation,
    CapturedFrame,
    OCRResult,
    WindowContext,
)
from paws_ai.monitoring.pipeline import ActivityPipeline
from paws_ai.monitoring.privacy.exclusions import ExclusionPolicy
from paws_ai.monitoring.privacy.settings import PrivacySettings, PrivacySettingsStore
from paws_ai.monitoring.scheduler import CaptureScheduler
from paws_ai.monitoring.service import ActivityMonitoringController
from paws_ai.storage.database import ActivityStore
from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtWidgets import QApplication

TODAY = date(2026, 12, 20)


def _obs(
    *,
    offset_seconds: float = 0.0,
    app: str = "Microsoft Edge",
    process_name: str = "msedge.exe",
    title: str = "",
    domain: str = "",
    page_title: str = "",
    ocr: str | None = None,
    browser_source: str = "",
    duration: float = 30.0,
    suppressed: bool = False,
    idle: bool = False,
) -> ActivityObservation:
    base = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    return ActivityObservation(
        observed_at=base + timedelta(seconds=offset_seconds),
        application=app,
        process_name=process_name,
        window_title=title,
        ocr_text=ocr,
        duration_seconds=duration,
        is_idle=idle,
        screen_changed=True,
        ocr_suppressed_sensitive=suppressed,
        domain=domain,
        page_title=page_title,
        browser_context_source=browser_source,
    )


class _FakeIdle:
    def idle_seconds(self) -> float:
        return 0.0


class _FakeCapture:
    def __init__(self) -> None:
        self.calls = 0

    def capture(self, _bounds: tuple[int, int, int, int] | None) -> CapturedFrame:
        self.calls += 1
        return CapturedFrame(bytes([100, 100, 100, 255] * 4), 2, 2, 0, 0)

    def close(self) -> None:
        pass


class _FakeChange:
    def __init__(self, changed: bool = False) -> None:
        self.changed = changed

    def has_significant_change(self, _frame: CapturedFrame) -> bool:
        return self.changed

    def reset(self) -> None:
        pass


class _FakeOCR:
    def __init__(self, text: str = "") -> None:
        self.text = text
        self.calls = 0

    def process(self, _frame: CapturedFrame) -> OCRResult:
        self.calls += 1
        return OCRResult(self.text or None, 0.9 if self.text else 0.0)

    def close(self) -> None:
        pass


class _FakeIntel(QObject):
    runtime_status_changed = Signal(object)
    inference_status_changed = Signal(object)
    classification_completed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.runtime_status = None
        self.inference_status = None

    def update_preferences(self, _prefs: object) -> None:
        pass


class RealtimeActivityIntelligenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.db_path)
        self.store.initialize()
        self.classifier = ActivityClassifier()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _mock_win32_window(
        self,
        exe_path: str,
        title: str,
        *,
        pid: int = 4242,
        hwnd: int = 9999,
        detector: BrowserContextDetector | None = None,
    ) -> WindowContext | None:
        provider = WindowsForegroundWindowProvider(browser_detector=detector)
        with (
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetForegroundWindow",
                return_value=hwnd,
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetWindowText",
                return_value=title,
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32process.GetWindowThreadProcessId",
                return_value=(1, pid),
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32api.OpenProcess",
                return_value=12345,
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32process.GetModuleFileNameEx",
                return_value=exe_path,
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetWindowRect",
                return_value=(0, 0, 800, 600),
            ),
            patch("paws_ai.monitoring.capture.windows.win32api.CloseHandle"),
        ):
            return provider.get_active_window()

    # 1. Edge foreground-window detection
    def test_01_edge_foreground_detection(self) -> None:
        uia = MagicMock()
        uia.read_active_url.return_value = ("github.com", "")
        win = self._mock_win32_window(
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            "PAWS AI - GitHub - Microsoft Edge",
            pid=1111,
            hwnd=2222,
            detector=BrowserContextDetector(uia_reader=uia),
        )
        assert win is not None
        self.assertEqual(win.application, "Microsoft Edge")
        self.assertEqual(win.process_name, "msedge.exe")
        self.assertEqual(win.process_id, 1111)
        self.assertEqual(win.window_handle, 2222)
        self.assertEqual(win.domain, "github.com")
        self.assertEqual(win.browser_context_source, "ui_automation")

    # 2. Chrome foreground-window detection
    def test_02_chrome_foreground_detection(self) -> None:
        uia = MagicMock()
        uia.read_active_url.return_value = ("arxiv.org", "")
        win = self._mock_win32_window(
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "Attention Is All You Need - arXiv - Google Chrome",
            pid=3333,
            hwnd=4444,
            detector=BrowserContextDetector(uia_reader=uia),
        )
        assert win is not None
        self.assertEqual(win.application, "Google Chrome")
        self.assertEqual(win.domain, "arxiv.org")
        self.assertEqual(win.browser_context_source, "ui_automation")

    # 3. Active browser tab changes reset scheduler backoff
    def test_03_active_browser_tab_change_resets_scheduler(self) -> None:
        win_state = {
            "win": WindowContext(
                application="Microsoft Edge",
                process_name="msedge.exe",
                window_title="Tab 1 - Microsoft Edge",
                bounds=(0, 0, 100, 100),
                window_handle=100,
                domain="github.com",
                page_title="Repo A",
                browser_context_source="extension",
            )
        }

        class _DynWin:
            def get_active_window(self) -> WindowContext:
                return win_state["win"]

        pipeline = ActivityPipeline(
            window_provider=_DynWin(),
            idle_detector=_FakeIdle(),
            capture=_FakeCapture(),
            change_detector=_FakeChange(changed=False),
            ocr=_FakeOCR(),
            exclusion_policy=ExclusionPolicy(),
            scheduler=CaptureScheduler(5, 60, 60),
        )
        r1 = pipeline.poll()
        self.assertEqual(r1.next_interval_seconds, 10)  # First poll, screen unchanged

        # Switch tab in same browser HWND -> domain & page_title change!
        win_state["win"] = WindowContext(
            application="Microsoft Edge",
            process_name="msedge.exe",
            window_title="Tab 2 - Microsoft Edge",
            bounds=(0, 0, 100, 100),
            window_handle=100,
            domain="youtube.com",
            page_title="Python tutorial - YouTube",
            browser_context_source="extension",
        )
        r2 = pipeline.poll()
        self.assertEqual(r2.next_interval_seconds, 5)
        assert r2.observation is not None
        self.assertEqual(r2.observation.domain, "youtube.com")
        self.assertEqual(r2.observation.browser_context_source, "extension")

    # 4. YouTube learning detection
    def test_04_youtube_learning_detection(self) -> None:
        for title in (
            "Python tutorial for beginners - YouTube",
            "Machine learning lecture 1 - Stanford - YouTube",
        ):
            res = self.classifier.classify_rules(
                _obs(title=title, domain="youtube.com", browser_source="extension")
            )
            self.assertIs(res.category, ActivityCategory.LEARNING)
            self.assertEqual(res.learning_mode, "passive")
            self.assertEqual(res.domain, "youtube.com")
            self.assertIn("YouTube —", res.activity_label)

    # 5. YouTube entertainment detection
    def test_05_youtube_entertainment_detection(self) -> None:
        comedy = self.classifier.classify_rules(
            _obs(title="Best comedy stand-up highlights - YouTube", domain="youtube.com")
        )
        self.assertIs(comedy.category, ActivityCategory.ENTERTAINMENT)
        self.assertEqual(comedy.secondary_category, "video")

        music = self.classifier.classify_rules(
            _obs(title="Lo-fi chill music album - YouTube", domain="youtube.com")
        )
        self.assertIs(music.category, ActivityCategory.ENTERTAINMENT)
        self.assertEqual(music.secondary_category, "music")
        self.assertEqual(music.activity_label, "YouTube — Music")

    # 6. Gmail identification & NO email body capture
    def test_06_gmail_identification_and_no_ocr_capture(self) -> None:
        capture = _FakeCapture()
        ocr = _FakeOCR("private email body text")
        gmail_win = WindowContext(
            application="Microsoft Edge",
            process_name="msedge.exe",
            window_title="Inbox (12) - Gmail - Microsoft Edge",
            bounds=(0, 0, 800, 600),
            domain="mail.google.com",
            page_title="Inbox (12) - Gmail",
            browser_context_source="extension",
        )

        class _GmailProvider:
            def get_active_window(self) -> WindowContext:
                return gmail_win

        pipeline = ActivityPipeline(
            window_provider=_GmailProvider(),
            idle_detector=_FakeIdle(),
            capture=capture,
            change_detector=_FakeChange(True),
            ocr=ocr,
            exclusion_policy=ExclusionPolicy(suppress_email_ocr=True),
            scheduler=CaptureScheduler(5, 60, 60),
        )
        poll = pipeline.poll()
        self.assertEqual(capture.calls, 0, "Gmail must NOT be screenshot-captured by default")
        self.assertEqual(ocr.calls, 0, "Gmail must NOT run OCR by default")
        assert poll.observation is not None
        self.assertIsNone(poll.observation.ocr_text)
        self.assertTrue(poll.observation.ocr_suppressed_sensitive)

        cls_res = self.classifier.classify_rules(poll.observation)
        self.assertIs(cls_res.category, ActivityCategory.COMMUNICATION)
        self.assertEqual(cls_res.activity_label, "Gmail — Email activity")
        self.assertNotIn("Inbox", cls_res.activity_label)

    # 7. Google Docs writing vs reading documentation
    def test_07_google_docs_writing_vs_reading(self) -> None:
        writing = self.classifier.classify_rules(
            _obs(title="Q4 Project Proposal - Google Docs", domain="docs.google.com")
        )
        self.assertIs(writing.category, ActivityCategory.WRITING)
        self.assertEqual(writing.activity_label, "Google Docs — Writing document")

        reading = self.classifier.classify_rules(
            _obs(title="API Documentation Reference - Google Docs", domain="docs.google.com")
        )
        self.assertIs(reading.category, ActivityCategory.READING)
        self.assertEqual(reading.learning_mode, "research")
        self.assertEqual(reading.activity_label, "Google Docs — Reading documentation")

    # 8. GitHub code review vs docs vs issues
    def test_08_github_nuanced_activities(self) -> None:
        review = self.classifier.classify_rules(
            _obs(title="Pull Request #42 · org/repo", domain="github.com")
        )
        self.assertIs(review.category, ActivityCategory.CODING)
        self.assertEqual(review.activity_label, "GitHub — Code review")

        docs = self.classifier.classify_rules(
            _obs(title="README.md · org/repo", domain="github.com")
        )
        self.assertIs(docs.category, ActivityCategory.RESEARCH)
        self.assertEqual(docs.activity_label, "GitHub — Project documentation")

        issues = self.classifier.classify_rules(
            _obs(title="Issues · org/repo", domain="github.com")
        )
        self.assertIs(issues.category, ActivityCategory.ADMINISTRATION)
        self.assertEqual(issues.activity_label, "GitHub — Managing issues")

    # 9. Research websites (Google Scholar, arXiv, Semantic Scholar)
    def test_09_research_website_identification(self) -> None:
        for domain, title, label_part in (
            ("scholar.google.com", "attention mechanism - Google Scholar", "Google Scholar"),
            ("arxiv.org", "2301.00001 - arXiv", "arXiv"),
            ("semanticscholar.org", "BERT paper - Semantic Scholar", "Semantic Scholar"),
        ):
            res = self.classifier.classify_rules(_obs(title=title, domain=domain))
            self.assertIs(res.category, ActivityCategory.RESEARCH)
            self.assertEqual(res.learning_mode, "research")
            self.assertIn(label_part, res.activity_label)

    # 10. VS Code coding detection
    def test_10_vscode_coding_detection(self) -> None:
        res = self.classifier.classify_rules(
            _obs(
                app=resolve_application_identity("Code.exe"),
                process_name="Code.exe",
                title="pipeline.py - PAWS AI - Visual Studio Code",
            )
        )
        self.assertIs(res.category, ActivityCategory.CODING)
        self.assertEqual(res.learning_mode, "applied")
        self.assertIn("Visual Studio Code", res.activity_label)

    # 11. Terminal debugging detection
    def test_11_terminal_debugging_detection(self) -> None:
        res = self.classifier.classify_rules(
            _obs(
                app=resolve_application_identity("WindowsTerminal.exe"),
                process_name="WindowsTerminal.exe",
                title="PowerShell",
                ocr="pytest -q\nAssertionError: boom",
            )
        )
        self.assertIs(res.category, ActivityCategory.DEBUGGING)
        self.assertEqual(res.learning_mode, "active")
        self.assertEqual(res.activity_label, "Windows Terminal — Debugging")

    # 12. Missing window titles & protected process fallback
    def test_12_missing_titles_and_protected_process_fallback(self) -> None:
        import pywintypes

        provider = WindowsForegroundWindowProvider()
        with (
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetForegroundWindow",
                return_value=777,
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetWindowText",
                return_value="",
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32process.GetWindowThreadProcessId",
                return_value=(1, 888),
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32api.OpenProcess",
                return_value=1234,
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32process.GetModuleFileNameEx",
                side_effect=pywintypes.error(5, "GetModuleFileNameEx", "Access denied"),
            ),
            patch.object(
                WindowsForegroundWindowProvider,
                "_query_full_process_image_name",
                return_value=r"C:\Windows\System32\taskmgr.exe",
            ),
            patch(
                "paws_ai.monitoring.capture.windows.win32gui.GetWindowRect",
                return_value=(0, 0, 500, 400),
            ),
            patch("paws_ai.monitoring.capture.windows.win32api.CloseHandle"),
        ):
            win = provider.get_active_window()
        assert win is not None
        self.assertEqual(win.process_name, "taskmgr.exe")
        self.assertEqual(win.window_title, "")

        unknown = self.classifier.classify_rules(
            _obs(app="Microsoft Edge", process_name="msedge.exe", title="")
        )
        self.assertIs(unknown.category, ActivityCategory.UNKNOWN)

    # 13. Sensitive-window & domain exclusions
    def test_13_sensitive_window_and_domain_exclusions(self) -> None:
        policy = ExclusionPolicy(excluded_domains=("bank.example.com",))
        self.assertEqual(
            policy.exclusion_reason(WindowContext("KeePassXC", "keepassxc.exe", "Passwords")),
            "sensitive application",
        )
        self.assertEqual(
            policy.exclusion_reason(
                WindowContext(
                    "Microsoft Edge",
                    "msedge.exe",
                    "Dashboard",
                    domain="secure.bank.example.com",
                )
            ),
            "excluded domain",
        )
        self.assertEqual(
            policy.exclusion_reason(
                WindowContext("Microsoft Edge", "msedge.exe", "Account Sign In")
            ),
            "sensitive window title",
        )

    # 14. Built-in browser detection falls back safely without any extension
    def test_14_builtin_browser_detection_and_ocr_domain_fallback(self) -> None:
        detector = BrowserContextDetector(uia_reader=None)
        ctx = detector.detect(
            hwnd=1,
            process_name="msedge.exe",
            window_title="Python Tutorial - YouTube - Microsoft Edge",
        )
        assert ctx is not None
        self.assertEqual(ctx.domain, "youtube.com")
        self.assertEqual(ctx.source, "window_title")

        # Unified pipeline enriches domain directly from built-in OCR when title/UIA lacks it
        window = WindowContext(
            process_name="msedge.exe",
            window_title="New Tab - Microsoft Edge",
            application="Microsoft Edge",
            window_handle=42,
        )
        pipeline = ActivityPipeline(
            window_provider=MagicMock(get_active_window=lambda: window),
            idle_detector=MagicMock(idle_seconds=lambda: 0.0),
            capture=MagicMock(capture=lambda _b: CapturedFrame(b"\x00" * 16, 2, 2, 0, 0)),
            change_detector=MagicMock(has_significant_change=lambda _f: True, reset=lambda: None),
            ocr=MagicMock(
                process=lambda _f: OCRResult(
                    text="https://arxiv.org/abs/1706.03762 Attention Is All You Need",
                    confidence=0.92,
                ),
                close=lambda: None,
            ),
            exclusion_policy=ExclusionPolicy(excluded_domains=("bank.example.com",)),
            scheduler=CaptureScheduler(5.0, 60.0, 60.0),
        )
        res = pipeline.poll()
        self.assertIsNotNone(res.observation)
        assert res.observation is not None
        self.assertEqual(res.observation.domain, "arxiv.org")
        self.assertEqual(res.observation.browser_context_source, "screen_ocr")

        # Excluded domain spotted via built-in OCR drops the observation cleanly
        pipeline_excl = ActivityPipeline(
            window_provider=MagicMock(get_active_window=lambda: window),
            idle_detector=MagicMock(idle_seconds=lambda: 0.0),
            capture=MagicMock(capture=lambda _b: CapturedFrame(b"\x00" * 16, 2, 2, 0, 0)),
            change_detector=MagicMock(has_significant_change=lambda _f: True, reset=lambda: None),
            ocr=MagicMock(
                process=lambda _f: OCRResult(
                    text="Sign in at https://bank.example.com/account",
                    confidence=0.95,
                ),
                close=lambda: None,
            ),
            exclusion_policy=ExclusionPolicy(excluded_domains=("bank.example.com",)),
            scheduler=CaptureScheduler(5.0, 60.0, 60.0),
        )
        self.assertIsNone(pipeline_excl.poll().observation)

    # 15. Monitoring restart without duplicate threads/sessions
    def test_15_monitoring_restart_no_duplicate_sessions(self) -> None:
        cfg = Settings(activity_database_path=self.db_path)
        ctrl = ActivityMonitoringController(
            cfg,
            pipeline_factory=lambda _s: MagicMock(
                poll=lambda cancelled=None: MagicMock(observation=None, next_interval_seconds=0.5),
                close=lambda: None,
                ocr_health=lambda: None,
                last_capture_ms=0.0,
                last_ocr_ms=0.0,
            ),
        )
        try:
            with patch.object(sys, "platform", "win32"):
                ctrl.set_enabled(True)
                first_ident = ctrl._thread.ident
                ctrl.set_enabled(False)
                ctrl.set_enabled(True)
                self.assertEqual(ctrl._thread.ident, first_ident)
                ctrl.set_enabled(False)
        finally:
            ctrl.shutdown(timeout_seconds=3.0)
        self.assertFalse(ctrl._thread.is_alive())

    # 16. Database ingestion & v5 round-trip
    def test_16_database_v5_ingestion_and_migration(self) -> None:
        obs = _obs(
            app="Microsoft Edge",
            title="Python Tutorial - YouTube",
            domain="youtube.com",
            page_title="Python Tutorial - YouTube",
            browser_source="extension",
            duration=600.0,
        )
        obs_id = self.store.add_observation(obs)
        self.store.update_classification(
            obs_id,
            "learning",
            0.86,
            source="rules",
            reason="Educational video cues detected.",
            evidence=("domain:youtube.com", "source:extension"),
            secondary_category="educational_video",
            learning_mode="passive",
            topic="Python",
            domain="youtube.com",
            activity_label="YouTube — Python",
        )
        saved = self.store.observations_for_date(TODAY)[0]
        self.assertEqual(saved.domain, "youtube.com")
        self.assertEqual(saved.browser_context_source, "extension")
        self.assertEqual(saved.activity_label, "YouTube — Python")

        # Verify PRAGMA user_version == 5
        conn = sqlite3.connect(self.db_path)
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 5)
        finally:
            conn.close()

    # 17. Live dashboard async refresh, coalesced timeline, and privacy controls
    def test_17_live_dashboard_timeline_coalescing_and_privacy_controls(self) -> None:
        # Two consecutive YouTube learning polls -> coalesced into one 09:00–09:10 block
        for i in range(2):
            obs = ActivityObservation(
                observed_at=datetime(2026, 12, 20, 9, i * 5, tzinfo=UTC),
                application="Microsoft Edge",
                process_name="msedge.exe",
                window_title="SECRET_TITLE",
                ocr_text="TOP_SECRET_OCR_BODY",
                activity_category="learning",
                confidence=0.86,
                duration_seconds=300.0,
                domain="youtube.com",
                browser_context_source="extension",
                learning_mode="passive",
                topic="Python",
                activity_label="YouTube — Python",
            )
            self.store.add_observation(obs)

        priv_store = PrivacySettingsStore(
            QSettings(str(Path(self._tmp.name) / "priv.ini"), QSettings.Format.IniFormat)
        )
        goal_store = DailyGoalStore(
            QSettings(str(Path(self._tmp.name) / "goals.ini"), QSettings.Format.IniFormat)
        )
        data = DashboardData(self.store)
        rich = data.rich_timeline(TODAY)
        self.assertEqual(len(rich), 1)
        self.assertEqual(rich[0].duration_seconds, 600.0)
        self.assertEqual(rich[0].observation_count, 2)
        self.assertNotIn("TOP_SECRET_OCR_BODY", str(rich[0]))
        self.assertNotIn("SECRET_TITLE", str(rich[0]))

        win = DashboardWindow(
            data,
            today_provider=lambda: TODAY,
            privacy_store=priv_store,
            goal_store=goal_store,
            confirm=lambda _t, _m: True,
        )
        try:
            self.assertEqual(win._act_timeline.rowCount(), 1)
            self.assertIn("youtube.com", win._overview_page.focus_card._context_label.text())
            win._privacy_page.priv_browser_uia.setChecked(False)
            win._privacy_page.excl_domains_input.setText("bank.example.com, private.org")
            win._save_privacy_settings()
            loaded = priv_store.load()
            self.assertFalse(loaded.browser_uia_enabled)
            self.assertEqual(loaded.excluded_domains, ("bank.example.com", "private.org"))
            self.assertIsInstance(PrivacySettings(), PrivacySettings)
        finally:
            win.close()

    # 18. Historical analytics remain stable
    def test_18_historical_analytics_stability(self) -> None:
        yesterday = TODAY - timedelta(days=1)
        obs = ActivityObservation(
            observed_at=datetime(yesterday.year, yesterday.month, yesterday.day, 10, 0, tzinfo=UTC),
            application="Visual Studio Code",
            process_name="Code.exe",
            window_title="app.py",
            ocr_text=None,
            activity_category="coding",
            confidence=0.9,
            duration_seconds=1800.0,
        )
        self.store.commit_daily_summary(build_daily_summary(yesterday, [obs], datetime.now(UTC)))
        trend = DashboardData(self.store).seven_day_trend(TODAY)
        self.assertEqual(len(trend), 7)
        y_point = [p for p in trend if p.day == yesterday][0]
        self.assertTrue(y_point.has_data)
        self.assertEqual(y_point.productive_seconds, 1800.0)

    # 19. Provider failure and recovery banners
    def test_19_provider_failure_and_recovery(self) -> None:
        intel = _FakeIntel()
        win = DashboardWindow(
            DashboardData(self.store),
            today_provider=lambda: TODAY,
            intelligence=intel,
            confirm=lambda _t, _m: True,
        )
        try:
            intel.inference_status_changed.emit(
                InferenceStatus(
                    state="unavailable",
                    reason="offline",
                    model_name="qwen3:8b",
                    provider_available=False,
                    banner_message=BANNER_AI_UNAVAILABLE,
                )
            )
            self.assertEqual(win._overview_page.ai_status_banner.text(), BANNER_AI_UNAVAILABLE)
            intel.inference_status_changed.emit(
                InferenceStatus(
                    state="ready",
                    reason="ok",
                    model_name="qwen3:8b",
                    provider_available=True,
                    banner_message=BANNER_AI_RESTORED,
                )
            )
            self.assertEqual(win._overview_page.ai_status_banner.text(), BANNER_AI_RESTORED)
        finally:
            win.close()

    # 20. Clean shutdown and live Windows UIA availability check
    def test_20_clean_shutdown_and_windows_uia_available(self) -> None:
        if sys.platform == "win32":
            self.assertTrue(WindowsUIABrowserReader.is_available())
        cfg = Settings(activity_database_path=self.db_path)
        ctrl = ActivityMonitoringController(cfg)
        ctrl.shutdown()
        time.sleep(0.05)

    def test_21_provider_payload_normalization_and_fallback_retention(self) -> None:
        from paws_ai.intelligence.models import ActivityClassification, ClassificationSource
        from paws_ai.intelligence.providers.ollama import (
            InferenceResponse,
            LocalModel,
            RuntimeStatus,
        )
        from paws_ai.intelligence.service import (
            ActivityIntelligenceController,
            _normalize_provider_payload,
        )
        from paws_ai.intelligence.settings import LocalAISettings

        obs = _obs(
            app="Google Chrome",
            process_name="chrome.exe",
            title="Wingify | Digital Experience Optimization - Google Chrome",
        )
        normalized = _normalize_provider_payload(
            {
                "category": "development",
                "confidence": 85,
                "evidence": ["window_title"],
                "extra_model_field": "ignored",
            },
            obs,
            use_ocr=False,
        )
        self.assertEqual(normalized["activity"], "coding")
        self.assertAlmostEqual(float(normalized["confidence"]), 0.85)
        self.assertEqual(normalized["evidence_fields"], ["window_title"])
        self.assertNotIn("extra_model_field", normalized)

        # Ensure _try_local_model retains non-UNKNOWN fallback when model returns unknown
        class _UnknownProvider:
            def check_runtime(self) -> RuntimeStatus:
                return RuntimeStatus(True, "test", (LocalModel("local:small", 1_000),))

            def chat_json(self, *_args, **_kwargs) -> InferenceResponse:
                return InferenceResponse(
                    {"activity": "unknown", "confidence": 0.2, "evidence_fields": []},
                    0.01,
                )

            def cancel_current_request(self) -> None:
                pass

        ctrl = ActivityIntelligenceController(
            self.db_path,
            LocalAISettings(
                local_ai_enabled=True,
                model_name="local:small",
                activity_insights_enabled=False,
            ),
            provider=_UnknownProvider(),
            memory_probe=lambda: 10**12,
        )
        try:
            ctrl._runtime_status = RuntimeStatus(
                True, "test", (LocalModel("local:small", 1_000),)
            )
            fallback = ActivityClassification(
                ActivityCategory.BROWSING,
                0.62,
                "Identifiable web page.",
                ("role:browser",),
                ClassificationSource.RULES,
                activity_label="Web — Browsing",
            )
            retained = ctrl._try_local_model(obs, fallback, ctrl._preferences_snapshot()[0], 0)
            self.assertIs(retained.category, ActivityCategory.BROWSING)
            self.assertEqual(retained.activity_label, "Web — Browsing")
        finally:
            ctrl.shutdown()

    def test_22_reclassify_unknown_observations_upgrades_stale_rows_safely(self) -> None:
        from dataclasses import replace as _replace

        # 1. Stale rule-based unknown row that should upgrade
        self.store.add_observation(
            _replace(
                _obs(
                    offset_seconds=0,
                    app="chrome.exe",
                    process_name="chrome.exe",
                    title="Mumbai Tech Internship Search - Google Gemini - Google Chrome",
                ),
                activity_category="unknown",
                classification_source="rules",
            )
        )
        # 2. Bare empty title row that must stay unknown
        self.store.add_observation(
            _replace(
                _obs(
                    offset_seconds=60,
                    app="chrome.exe",
                    process_name="chrome.exe",
                    title="",
                ),
                activity_category="unknown",
                classification_source="rules",
            )
        )
        # 3. Sensitive OCR suppressed row that must stay unknown
        self.store.add_observation(
            _replace(
                _obs(
                    offset_seconds=120,
                    app="chrome.exe",
                    process_name="chrome.exe",
                    title="Google Maps - Google Chrome",
                    suppressed=True,
                ),
                activity_category="unknown",
                classification_source="rules",
            )
        )
        # 4. Bare YouTube row that must stay unknown
        self.store.add_observation(
            _replace(
                _obs(
                    offset_seconds=180,
                    app="msedge.exe",
                    process_name="msedge.exe",
                    title="YouTube - Microsoft Edge",
                ),
                activity_category="unknown",
                classification_source="rules",
            )
        )

        upgraded = self.store.reclassify_unknown_observations(self.classifier.classify_rules)
        self.assertEqual(upgraded, 1)

        rows = self.store.observations_for_date(TODAY)
        self.assertEqual(rows[0].application, "Google Chrome")
        self.assertEqual(rows[0].activity_category, "job_search")
        self.assertEqual(rows[0].activity_label, "Gemini — Job search")
        self.assertEqual(rows[1].activity_category, "unknown")
        self.assertEqual(rows[2].activity_category, "unknown")
        self.assertEqual(rows[3].activity_category, "unknown")


if __name__ == "__main__":
    unittest.main()
