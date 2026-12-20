"""Built-in, privacy-safe browser and screen context detection components."""

from paws_ai.monitoring.browser.detector import BrowserContextDetector
from paws_ai.monitoring.browser.models import (
    BrowserTabContext,
    clean_browser_window_title,
    extract_domain_from_ocr_text,
    infer_domain_from_title,
    sanitize_url_and_domain,
    site_display_name,
)
from paws_ai.monitoring.browser.uia import WindowsUIABrowserReader

__all__ = [
    "BrowserContextDetector",
    "BrowserTabContext",
    "WindowsUIABrowserReader",
    "clean_browser_window_title",
    "extract_domain_from_ocr_text",
    "infer_domain_from_title",
    "sanitize_url_and_domain",
    "site_display_name",
]
