from collections.abc import Iterable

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
    ) -> None:
        self._excluded_processes = DEFAULT_EXCLUDED_PROCESSES | frozenset(
            process.casefold().strip() for process in excluded_processes if process.strip()
        )
        self._sensitive_title_terms = tuple(
            term.casefold().strip()
            for term in (*DEFAULT_SENSITIVE_TITLE_TERMS, *sensitive_title_terms)
            if term.strip()
        )

    def exclusion_reason(self, window: WindowContext) -> str | None:
        if window.is_locked:
            return "lock screen"
        if window.process_name.casefold() in self._excluded_processes:
            return "sensitive application"
        title = window.window_title.casefold()
        if any(term in title for term in self._sensitive_title_terms):
            return "sensitive window title"
        return None
