"""Built-in browser context detector: Windows UI Automation -> window title."""

from __future__ import annotations

from datetime import UTC, datetime

from paws_ai.monitoring.browser.models import (
    BrowserTabContext,
    clean_browser_window_title,
    infer_domain_from_title,
)
from paws_ai.monitoring.browser.uia import WindowsUIABrowserReader
from paws_ai.monitoring.capture.app_identity import resolve_application_identity


class BrowserContextDetector:
    """Resolve minimal active-tab context using built-in Windows detection."""

    def __init__(
        self,
        *,
        uia_reader: WindowsUIABrowserReader | None = None,
        share_url_path: bool = False,
    ) -> None:
        self._uia_reader = uia_reader
        self._share_url_path = bool(share_url_path)

    def detect(
        self,
        *,
        hwnd: int,
        process_name: str,
        window_title: str,
    ) -> BrowserTabContext | None:
        browser_name = resolve_application_identity(process_name, "", window_title)
        cleaned_title = clean_browser_window_title(window_title)

        # Layer 1: Built-in Windows UI Automation address bar reader (Chromium browsers).
        if self._uia_reader is not None and hwnd:
            uia_domain, uia_url = self._uia_reader.read_active_url(
                hwnd,
                process_name,
                window_title,
                include_url_path=self._share_url_path,
            )
            if uia_domain:
                return BrowserTabContext(
                    browser=browser_name,
                    domain=uia_domain,
                    page_title=cleaned_title,
                    url=uia_url,
                    observed_at=datetime.now(UTC),
                    source="ui_automation",
                )

        # Layer 2: Conservative window-title fallback.
        inferred_domain = infer_domain_from_title(cleaned_title)
        if not inferred_domain and not cleaned_title:
            return None
        return BrowserTabContext(
            browser=browser_name,
            domain=inferred_domain,
            page_title=cleaned_title,
            url="",
            observed_at=datetime.now(UTC),
            source="window_title",
        )
