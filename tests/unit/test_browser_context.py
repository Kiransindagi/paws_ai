"""Unit tests for built-in browser context detection, URL sanitization, OCR domains, and UIA."""

from __future__ import annotations

import sys
import unittest
from unittest.mock import MagicMock

from paws_ai.monitoring.browser.detector import BrowserContextDetector
from paws_ai.monitoring.browser.models import (
    clean_browser_window_title,
    domain_matches,
    extract_domain_from_ocr_text,
    infer_domain_from_title,
    sanitize_url_and_domain,
    site_display_name,
)
from paws_ai.monitoring.browser.uia import WindowsUIABrowserReader


class BrowserModelsTests(unittest.TestCase):
    def test_clean_browser_window_title_strips_browser_and_profile_suffixes(self) -> None:
        self.assertEqual(
            clean_browser_window_title(
                "Python Tutorial - YouTube and 4 more pages - Personal - Microsoft Edge"
            ),
            "Python Tutorial - YouTube",
        )
        self.assertEqual(
            clean_browser_window_title("Attention Is All You Need - arXiv - Google Chrome"),
            "Attention Is All You Need - arXiv",
        )
        self.assertEqual(
            clean_browser_window_title("Inbox (3) - Gmail - Work - Microsoft Edge"),
            "Inbox (3) - Gmail",
        )

    def test_sanitize_url_and_domain_strips_queries_and_rejects_internal_schemes(self) -> None:
        self.assertEqual(
            sanitize_url_and_domain("https://www.youtube.com/watch?v=abc123&token=secret#t=10"),
            ("youtube.com", ""),
        )
        self.assertEqual(
            sanitize_url_and_domain(
                "https://github.com/owner/repo/pull/42?tab=files#diff",
                include_url_path=True,
            ),
            ("github.com", "https://github.com/owner/repo/pull/42"),
        )
        # Sensitive auth path drops path even when include_url_path=True
        self.assertEqual(
            sanitize_url_and_domain(
                "https://github.com/login/oauth/authorize?client_id=123",
                include_url_path=True,
            ),
            ("github.com", ""),
        )
        # Schemeless Chromium address-bar strings work
        self.assertEqual(
            sanitize_url_and_domain("arxiv.org/abs/1706.03762", include_url_path=True),
            ("arxiv.org", "https://arxiv.org/abs/1706.03762"),
        )
        # Internal / private targets rejected
        for bad in (
            "edge://settings/privacy",
            "chrome://extensions",
            "about:blank",
            "file:///C:/secret.txt",
            "javascript:alert(1)",
            "http://127.0.0.1:8080/admin",
            "http://localhost:3000/app",
        ):
            self.assertEqual(sanitize_url_and_domain(bad, include_url_path=True), ("", ""))

    def test_domain_matches_and_title_inference(self) -> None:
        self.assertTrue(domain_matches("mail.google.com", "mail.google.com"))
        self.assertTrue(domain_matches("sub.example.com", "example.com"))
        self.assertFalse(domain_matches("notexample.com", "example.com"))
        self.assertEqual(infer_domain_from_title("Python Tutorial - YouTube"), "youtube.com")
        self.assertEqual(infer_domain_from_title("Inbox - Gmail"), "mail.google.com")
        self.assertEqual(
            infer_domain_from_title("Transformer paper - Semantic Scholar"),
            "semanticscholar.org",
        )
        self.assertEqual(infer_domain_from_title("Instagram"), "instagram.com")
        self.assertEqual(site_display_name("instagram.com"), "Instagram")
        self.assertEqual(site_display_name("youtube.com"), "YouTube")
        self.assertEqual(site_display_name("github.com"), "GitHub")
        self.assertEqual(site_display_name("x.com"), "X")
        self.assertEqual(site_display_name("medium.com"), "Medium")

    def test_extract_domain_from_ocr_text(self) -> None:
        self.assertEqual(
            extract_domain_from_ocr_text("Watch https://www.youtube.com/watch?v=abc Python"),
            "youtube.com",
        )
        self.assertEqual(
            extract_domain_from_ocr_text("Pull Request on github.com/org/repo"),
            "github.com",
        )
        self.assertEqual(
            extract_domain_from_ocr_text("Paper: arxiv.org/abs/2401.00001"),
            "arxiv.org",
        )
        # Internal / loopback URLs are rejected
        self.assertEqual(extract_domain_from_ocr_text("http://127.0.0.1:11434/api/tags"), "")
        self.assertEqual(extract_domain_from_ocr_text("http://localhost:3000/dashboard"), "")
        self.assertEqual(extract_domain_from_ocr_text("Just plain editor text"), "")


class BrowserDetectorFallbackTests(unittest.TestCase):
    def test_layer_precedence_uia_then_title(self) -> None:
        uia = MagicMock()
        uia.read_active_url.return_value = ("github.com", "")
        detector = BrowserContextDetector(uia_reader=uia)

        ctx = detector.detect(
            hwnd=123,
            process_name="msedge.exe",
            window_title="paws_ai - Microsoft Edge",
        )
        self.assertIsNotNone(ctx)
        assert ctx is not None
        self.assertEqual(ctx.domain, "github.com")
        self.assertEqual(ctx.source, "ui_automation")

        # Falls back to title inference when UIA returns empty
        uia.read_active_url.return_value = ("", "")
        ctx2 = detector.detect(
            hwnd=123,
            process_name="chrome.exe",
            window_title="Machine Learning Lecture - YouTube - Google Chrome",
        )
        self.assertIsNotNone(ctx2)
        assert ctx2 is not None
        self.assertEqual(ctx2.domain, "youtube.com")
        self.assertEqual(ctx2.source, "window_title")

    @unittest.skipUnless(sys.platform == "win32", "Windows-only COM check")
    def test_windows_uia_com_is_available(self) -> None:
        self.assertTrue(WindowsUIABrowserReader.is_available())


if __name__ == "__main__":
    unittest.main()
