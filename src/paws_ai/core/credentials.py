"""Secure credential storage backed by Windows Credential Manager and env vars.

Secrets are never persisted to SQLite, QSettings, or plaintext files. If the
OS credential vault is unavailable, operations fail explicitly with
``CredentialStoreError`` rather than falling back to insecure storage.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from typing import Protocol

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168

_PROVIDER_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TARGET_PREFIX = "PAWS_AI/"


class CredentialStoreError(RuntimeError):
    """Raised when secure credential storage cannot complete an operation."""


class CredentialStore(Protocol):
    """Protocol for secret API-key storage."""

    def get(self, provider: str) -> str | None: ...

    def set(self, provider: str, value: str) -> None: ...

    def delete(self, provider: str) -> None: ...


class _CredentialBackend(Protocol):
    """Internal injectable backend for Windows Credential Manager operations."""

    def read(self, target_name: str) -> str | None: ...

    def write(self, target_name: str, secret: str) -> None: ...

    def delete(self, target_name: str) -> None: ...


def normalize_provider_name(provider: str) -> str:
    """Validate and normalize a provider identifier for credential lookups."""
    if not isinstance(provider, str):
        raise ValueError("Provider name must be a string.")
    stripped = provider.strip()
    if not _PROVIDER_NAME_RE.fullmatch(stripped):
        raise ValueError(
            "Provider name must contain only ASCII letters, digits, hyphens, or underscores."
        )
    return stripped.lower()


def mask_credential(value: str | None) -> str:
    """Return a masked display representation of an API credential."""
    if not value:
        return ""
    stripped = value.strip()
    if not stripped:
        return ""
    if len(stripped) <= 8:
        return "****"
    return f"{stripped[:3]}...{stripped[-4:]}"


def _build_win32_backend() -> _CredentialBackend:
    """Create a ctypes-backed Windows Credential Manager backend."""
    if sys.platform != "win32":
        raise CredentialStoreError(
            "Windows Credential Manager is only available on Windows."
        )
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError as error:
        raise CredentialStoreError(
            "Windows Credential Manager ctypes support is unavailable."
        ) from error

    class FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    class CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    PCREDENTIALW = ctypes.POINTER(CREDENTIALW)

    advapi32 = ctypes.windll.advapi32
    kernel32 = ctypes.windll.kernel32

    advapi32.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(PCREDENTIALW),
    ]
    advapi32.CredReadW.restype = wintypes.BOOL

    advapi32.CredWriteW.argtypes = [PCREDENTIALW, wintypes.DWORD]
    advapi32.CredWriteW.restype = wintypes.BOOL

    advapi32.CredDeleteW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    advapi32.CredDeleteW.restype = wintypes.BOOL

    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    advapi32.CredFree.restype = None

    kernel32.GetLastError.argtypes = []
    kernel32.GetLastError.restype = wintypes.DWORD

    class Win32CredBackend:
        def read(self, target_name: str) -> str | None:
            cred_ptr = PCREDENTIALW()
            ok = advapi32.CredReadW(
                target_name,
                CRED_TYPE_GENERIC,
                0,
                ctypes.byref(cred_ptr),
            )
            if not ok:
                err = int(kernel32.GetLastError())
                if err == ERROR_NOT_FOUND:
                    return None
                raise CredentialStoreError(
                    f"Windows Credential Manager read failed (error {err})."
                )
            try:
                cred = cred_ptr.contents
                blob_size = int(cred.CredentialBlobSize)
                if blob_size <= 0 or not cred.CredentialBlob:
                    return None
                raw = ctypes.string_at(cred.CredentialBlob, blob_size)
                return raw.decode("utf-16-le")
            except UnicodeDecodeError as error:
                raise CredentialStoreError(
                    "Stored credential data could not be decoded."
                ) from error
            finally:
                advapi32.CredFree(cred_ptr)

        def write(self, target_name: str, secret: str) -> None:
            encoded = secret.encode("utf-16-le")
            buf = (ctypes.c_ubyte * len(encoded)).from_buffer_copy(encoded)
            cred = CREDENTIALW()
            cred.Flags = 0
            cred.Type = CRED_TYPE_GENERIC
            cred.TargetName = target_name
            cred.Comment = "PAWS AI provider credential"
            cred.CredentialBlobSize = len(encoded)
            cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
            cred.Persist = CRED_PERSIST_LOCAL_MACHINE
            cred.UserName = "PAWS AI"
            ok = advapi32.CredWriteW(ctypes.byref(cred), 0)
            if not ok:
                err = int(kernel32.GetLastError())
                raise CredentialStoreError(
                    f"Windows Credential Manager write failed (error {err})."
                )

        def delete(self, target_name: str) -> None:
            ok = advapi32.CredDeleteW(target_name, CRED_TYPE_GENERIC, 0)
            if not ok:
                err = int(kernel32.GetLastError())
                if err == ERROR_NOT_FOUND:
                    return
                raise CredentialStoreError(
                    f"Windows Credential Manager delete failed (error {err})."
                )

    return Win32CredBackend()


class WindowsCredentialStore:
    """Credential store backed by Windows Credential Manager (DPAPI-protected).

    Safe to import on non-Windows platforms; raises ``CredentialStoreError``
    when called outside Windows or if the vault API fails.
    """

    def __init__(
        self,
        *,
        prefix: str = _TARGET_PREFIX,
        _backend: _CredentialBackend | None = None,
    ) -> None:
        self._prefix = prefix
        self._backend = _backend

    def _target_name(self, provider: str) -> str:
        return f"{self._prefix}{normalize_provider_name(provider)}"

    def _get_backend(self) -> _CredentialBackend:
        if self._backend is not None:
            return self._backend
        return _build_win32_backend()

    def get(self, provider: str) -> str | None:
        target = self._target_name(provider)
        backend = self._get_backend()
        value = backend.read(target)
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    def set(self, provider: str, value: str) -> None:
        target = self._target_name(provider)
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Credential value cannot be empty.")
        backend = self._get_backend()
        backend.write(target, value.strip())

    def delete(self, provider: str) -> None:
        target = self._target_name(provider)
        backend = self._get_backend()
        backend.delete(target)


class EnvCredentialStore:
    """Read-only credential store backed by ``PAWS_<PROVIDER>_API_KEY`` env vars."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._environ = os.environ if environ is None else environ

    @staticmethod
    def env_var_name(provider: str) -> str:
        normalized = normalize_provider_name(provider).upper().replace("-", "_")
        return f"PAWS_{normalized}_API_KEY"

    def get(self, provider: str) -> str | None:
        key = self.env_var_name(provider)
        raw = self._environ.get(key)
        if raw is None:
            return None
        stripped = raw.strip()
        return stripped or None

    def set(self, provider: str, value: str) -> None:
        del provider, value
        raise CredentialStoreError("Environment variable credential store is read-only.")

    def delete(self, provider: str) -> None:
        del provider
        raise CredentialStoreError("Environment variable credential store is read-only.")


class ChainedCredentialStore:
    """Read from an override store first (env), then fall back to primary OS store.

    Writes and deletes always go strictly to the primary store.
    """

    def __init__(
        self,
        override_store: CredentialStore,
        primary_store: CredentialStore,
    ) -> None:
        self._override = override_store
        self._primary = primary_store

    def get(self, provider: str) -> str | None:
        override = self._override.get(provider)
        if override is not None:
            return override
        return self._primary.get(provider)

    def set(self, provider: str, value: str) -> None:
        self._primary.set(provider, value)

    def delete(self, provider: str) -> None:
        self._primary.delete(provider)


def default_credential_store() -> CredentialStore:
    """Return the standard PAWS AI credential store chain."""
    return ChainedCredentialStore(EnvCredentialStore(), WindowsCredentialStore())
