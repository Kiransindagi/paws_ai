from collections.abc import Iterable

from paws_ai.monitoring.browser.models import domain_matches
from paws_ai.monitoring.capture.app_identity import is_browser_process
from paws_ai.monitoring.models import WindowContext

DEFAULT_EXCLUDED_PROCESSES = frozenset(
    {
        "1password.exe",
        "bitwarden.exe",
        "credwiz.exe",
        "credentialuibroker.exe",
        "dashlane.exe",
        "keepass.exe",
        "keepassxc.exe",
        "keeperpasswordmanager.exe",
        "lastpass.exe",
        "lockapp.exe",
        "logonui.exe",
        "logonwindows.exe",
        "protonpass.exe",
    }
)

DEFAULT_EXCLUDED_DOMAINS = frozenset(
    {
        "vault.bitwarden.com",
        "my.1password.com",
        "lastpass.com",
        "dashlane.com",
        "pass.proton.me",
        "accounts.google.com",
        "login.microsoftonline.com",
        "login.live.com",
        "auth0.com",
        "okta.com",
    }
)

DEFAULT_NO_OCR_DOMAINS = frozenset(
    {
        "mail.google.com",
        "outlook.live.com",
        "outlook.office.com",
        "outlook.office365.com",
        "mail.yahoo.com",
        "mail.proton.me",
        "web.whatsapp.com",
        "messages.google.com",
    }
)

DEFAULT_SENSITIVE_TITLE_TERMS = (
    "password",
    "passcode",
    "passphrase",
    "credential",
    "vault",
    "login",
    "sign in",
    "sign-in",
    "log in",
    "log-in",
    "two-factor",
    "windows security",
    "verification code",
    "security key",
    "recovery code",
    "private key",
)


class ExclusionPolicy:
    def __init__(
        self,
        excluded_processes: Iterable[str] = (),
        sensitive_title_terms: Iterable[str] = (),
        excluded_domains: Iterable[str] = (),
        *,
        suppress_email_ocr: bool = True,
    ) -> None:
        self._excluded_processes = DEFAULT_EXCLUDED_PROCESSES | frozenset(
            process.casefold().strip() for process in excluded_processes if process.strip()
        )
        self._sensitive_title_terms = tuple(
            term.casefold().strip()
            for term in (*DEFAULT_SENSITIVE_TITLE_TERMS, *sensitive_title_terms)
            if term.strip()
        )
        self._excluded_domains = DEFAULT_EXCLUDED_DOMAINS | frozenset(
            domain.casefold().strip().removeprefix("www.")
            for domain in excluded_domains
            if domain.strip()
        )
        self._suppress_email_ocr = bool(suppress_email_ocr)

    def is_domain_excluded(self, domain: str) -> bool:
        return bool(
            domain
            and any(domain_matches(domain, pattern) for pattern in self._excluded_domains)
        )

    def exclusion_reason(self, window: WindowContext) -> str | None:
        if window.is_locked:
            return "lock screen"
        if window.process_name.casefold() in self._excluded_processes:
            return "sensitive application"
        if self.is_domain_excluded(window.domain):
            return "excluded domain"
        title = window.window_title.casefold()
        if any(term in title for term in self._sensitive_title_terms):
            return "sensitive window title"
        return None

    def suppress_ocr_reason(self, window: WindowContext) -> str | None:
        """Return a reason if screen capture/OCR must be skipped while keeping metadata."""
        if not self._suppress_email_ocr:
            return None
        if window.domain and any(
            domain_matches(window.domain, pattern) for pattern in DEFAULT_NO_OCR_DOMAINS
        ):
            return "webmail_body_protection"
        if is_browser_process(window.process_name):
            title = (window.page_title or window.window_title).casefold()
            if "gmail" in title:
                return "webmail_body_protection"
        return None
