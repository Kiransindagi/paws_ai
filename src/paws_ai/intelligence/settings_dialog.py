"""AI provider, model, privacy, and credential settings dialog."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from paws_ai.core.credentials import (
    CredentialStore,
    CredentialStoreError,
    mask_credential,
)
from paws_ai.intelligence.providers.ollama import RuntimeStatus
from paws_ai.intelligence.providers.registry import (
    BUILTIN_PROVIDER_CONFIGS,
    ProviderStatusReport,
)
from paws_ai.intelligence.settings import LocalAISettings

_PROVIDER_ORDER = (
    "ollama",
    "lmstudio",
    "llamacpp",
    "custom",
    "openai",
    "gemini",
    "nvidia",
)

ConnectionTester = Callable[[LocalAISettings], ProviderStatusReport]


class LocalAISettingsDialog(QDialog):
    def __init__(
        self,
        preferences: LocalAISettings,
        runtime_status: RuntimeStatus,
        parent: QWidget | None = None,
        *,
        credential_store: CredentialStore | None = None,
        connection_tester: ConnectionTester | None = None,
    ) -> None:
        super().__init__(parent)
        self._initial_preferences = preferences
        self._credential_store = credential_store
        self._connection_tester = connection_tester
        self._clear_key_requested = False
        self._endpoint_values: dict[str, str] = {
            "ollama": preferences.ollama_base_url,
            "lmstudio": preferences.lmstudio_base_url,
            "llamacpp": preferences.llamacpp_base_url,
            "custom": preferences.custom_base_url,
        }
        self._active_provider_id = preferences.provider_id.strip().lower()
        self.setWindowTitle("AI provider settings")
        self.setMinimumWidth(480)

        form = QFormLayout()
        self.local_ai_enabled = QCheckBox(
            "Enable AI-assisted classification",
            self,
        )
        self.local_ai_enabled.setChecked(preferences.local_ai_enabled)
        form.addRow("AI classification", self.local_ai_enabled)

        self.provider = QComboBox(self)
        self.provider.setAccessibleName("AI provider")
        for provider_id in _PROVIDER_ORDER:
            config = BUILTIN_PROVIDER_CONFIGS[provider_id]
            self.provider.addItem(config.display_name, provider_id)
        provider_index = self.provider.findData(self._active_provider_id)
        if provider_index >= 0:
            self.provider.setCurrentIndex(provider_index)
        form.addRow("Primary provider", self.provider)

        self.model = QComboBox(self)
        self.model.setEditable(True)
        self.model.setAccessibleName("AI model")
        self._selected_model = preferences.model_name
        form.addRow("Model", self.model)

        self.endpoint_url = QLineEdit(self)
        self.endpoint_url.setPlaceholderText("http://127.0.0.1:11434")
        self.endpoint_url.setAccessibleName("Endpoint URL")
        form.addRow("Local endpoint", self.endpoint_url)

        key_row = QHBoxLayout()
        self.api_key = QLineEdit(self)
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("Enter new API key (stored in Windows Credential Manager)")
        self.api_key.setAccessibleName("API key")
        self.clear_api_key_button = QPushButton("Clear", self)
        self.clear_api_key_button.clicked.connect(self._request_clear_api_key)
        key_row.addWidget(self.api_key, 1)
        key_row.addWidget(self.clear_api_key_button)
        form.addRow("API key", key_row)

        self.api_key_status = QLabel(self)
        self.api_key_status.setWordWrap(True)
        form.addRow("Stored key", self.api_key_status)

        self.local_only_mode = QCheckBox(
            "Local-only mode (block all cloud providers)",
            self,
        )
        self.local_only_mode.setChecked(preferences.local_only_mode)
        form.addRow("Privacy mode", self.local_only_mode)

        self.cloud_consent = QCheckBox(
            "Allow sending bounded metadata/non-sensitive text to cloud providers",
            self,
        )
        self.cloud_consent.setChecked(preferences.cloud_consent_granted)
        form.addRow("Cloud consent", self.cloud_consent)

        self.fallback_provider = QComboBox(self)
        self.fallback_provider.addItem("None (rule-based fallback)", "")
        for provider_id in _PROVIDER_ORDER:
            config = BUILTIN_PROVIDER_CONFIGS[provider_id]
            self.fallback_provider.addItem(config.display_name, provider_id)
        fallback_index = self.fallback_provider.findData(
            (preferences.fallback_provider_id or "").strip().lower()
        )
        if fallback_index >= 0:
            self.fallback_provider.setCurrentIndex(fallback_index)
        form.addRow("Fallback provider", self.fallback_provider)

        self.fallback_model = QLineEdit(self)
        self.fallback_model.setPlaceholderText("Optional fallback model name")
        self.fallback_model.setText(preferences.fallback_model_name)
        form.addRow("Fallback model", self.fallback_model)

        self.inference_interval = QSpinBox(self)
        self.inference_interval.setRange(15, 600)
        self.inference_interval.setSingleStep(15)
        self.inference_interval.setSuffix(" seconds")
        self.inference_interval.setValue(preferences.inference_interval_seconds)
        form.addRow("Minimum inference interval", self.inference_interval)

        self.confidence_threshold = QDoubleSpinBox(self)
        self.confidence_threshold.setRange(0.5, 0.95)
        self.confidence_threshold.setSingleStep(0.05)
        self.confidence_threshold.setDecimals(2)
        self.confidence_threshold.setValue(preferences.confidence_threshold)
        form.addRow("Minimum confidence", self.confidence_threshold)

        self.ocr_classification = QCheckBox(
            "Use locally extracted OCR text",
            self,
        )
        self.ocr_classification.setChecked(
            preferences.ocr_classification_enabled
        )
        form.addRow("OCR-based classification", self.ocr_classification)

        self.activity_insights = QCheckBox(
            "Calculate in-memory activity insights",
            self,
        )
        self.activity_insights.setChecked(
            preferences.activity_insights_enabled
        )
        form.addRow("Activity insights", self.activity_insights)

        test_row = QHBoxLayout()
        self.test_connection_button = QPushButton("Test connection", self)
        self.test_connection_button.clicked.connect(self._on_test_connection)
        self.connection_status = QLabel("Not tested.", self)
        self.connection_status.setWordWrap(True)
        test_row.addWidget(self.test_connection_button)
        test_row.addWidget(self.connection_status, 1)

        self.runtime_status = QLabel(self)
        self.runtime_status.setWordWrap(True)
        self.runtime_status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        privacy_note = QLabel(
            "Monitoring must also be enabled separately. Screenshots are never "
            "sent to any AI provider. Excluded windows and sensitive OCR text "
            "are never transmitted. API keys are stored only in Windows "
            "Credential Manager (never in SQLite or QSettings). PAWS AI never "
            "downloads models automatically.",
            self,
        )
        privacy_note.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(test_row)
        layout.addWidget(self.runtime_status)
        layout.addWidget(privacy_note)
        layout.addWidget(buttons)

        self.provider.currentIndexChanged.connect(self._on_provider_changed)
        self._sync_provider_fields(self._active_provider_id)
        self.update_runtime_status(runtime_status)

    def _current_provider_id(self) -> str:
        raw = self.provider.currentData()
        if isinstance(raw, str) and raw.strip():
            return raw.strip().lower()
        return self._initial_preferences.provider_id.strip().lower()

    def _save_current_endpoint(self) -> None:
        if self._active_provider_id in self._endpoint_values:
            text = self.endpoint_url.text().strip()
            if text:
                self._endpoint_values[self._active_provider_id] = text

    def _on_provider_changed(self) -> None:
        # Never modify local_only_mode or cloud_consent when switching providers.
        self._save_current_endpoint()
        new_id = self._current_provider_id()
        self._active_provider_id = new_id
        self._clear_key_requested = False
        self.api_key.clear()
        self._sync_provider_fields(new_id)

    def _sync_provider_fields(self, provider_id: str) -> None:
        config = BUILTIN_PROVIDER_CONFIGS.get(provider_id)
        is_local_endpoint = provider_id in self._endpoint_values
        self.endpoint_url.setEnabled(is_local_endpoint)
        if is_local_endpoint:
            self.endpoint_url.setText(self._endpoint_values[provider_id])
        else:
            self.endpoint_url.setText(config.base_url if config is not None else "")

        needs_key = bool(config and (config.capabilities.requires_api_key or config.credential_ref))
        self.api_key.setEnabled(needs_key)
        self.clear_api_key_button.setEnabled(needs_key and self._credential_store is not None)
        self._update_key_status(provider_id)

    def _update_key_status(self, provider_id: str) -> None:
        config = BUILTIN_PROVIDER_CONFIGS.get(provider_id)
        if config is None or (
            not config.capabilities.requires_api_key and not config.credential_ref
        ):
            self.api_key_status.setText("Not required for this local provider.")
            return
        if self._credential_store is None:
            self.api_key_status.setText("Credential store unavailable in this view.")
            return
        try:
            stored = self._credential_store.get(provider_id)
        except CredentialStoreError:
            self.api_key_status.setText("Credential store unavailable.")
            return
        if stored:
            self.api_key_status.setText(f"Configured ({mask_credential(stored)})")
        else:
            self.api_key_status.setText("Not configured.")

    def _request_clear_api_key(self) -> None:
        self._clear_key_requested = True
        self.api_key.clear()
        self.api_key_status.setText("Will be removed on Save.")

    def apply_credential_changes(self) -> tuple[bool, str]:
        """Persist or delete API key strictly through ``CredentialStore``."""
        provider_id = self._current_provider_id()
        typed_key = self.api_key.text().strip()
        if not typed_key and not self._clear_key_requested:
            return True, ""
        if self._credential_store is None:
            return False, "Credential store is unavailable; key was not saved."
        try:
            if typed_key:
                self._credential_store.set(provider_id, typed_key)
                self.api_key.clear()
                self._clear_key_requested = False
                return True, f"Stored credential ({mask_credential(typed_key)})."
            self._credential_store.delete(provider_id)
            self._clear_key_requested = False
            return True, "Stored credential removed."
        except (CredentialStoreError, ValueError):
            self.api_key.clear()
            return False, "Credential update failed; check Windows Credential Manager."

    def _on_test_connection(self) -> None:
        if self._connection_tester is None:
            self.connection_status.setText("Connection testing unavailable in this view.")
            return
        report = self._connection_tester(self.preferences())
        self.connection_status.setText(f"{report.headline}: {report.detail}")

    def preferences(self) -> LocalAISettings:
        self._save_current_endpoint()
        provider_id = self._current_provider_id()
        data = self.model.currentData()
        typed = self.model.currentText().strip()
        if (
            isinstance(data, str)
            and data.strip()
            and self.model.itemText(self.model.currentIndex()) == typed
        ):
            model_name = data.strip()
        elif typed:
            model_name = typed
        else:
            model_name = self._initial_preferences.model_name or "qwen3:8b"
        raw_fallback = self.fallback_provider.currentData()
        fallback_provider_id = (
            raw_fallback.strip().lower()
            if isinstance(raw_fallback, str) and raw_fallback.strip()
            else None
        )
        return replace(
            self._initial_preferences,
            local_ai_enabled=self.local_ai_enabled.isChecked(),
            model_name=model_name,
            inference_interval_seconds=self.inference_interval.value(),
            confidence_threshold=self.confidence_threshold.value(),
            ocr_classification_enabled=self.ocr_classification.isChecked(),
            activity_insights_enabled=self.activity_insights.isChecked(),
            provider_id=provider_id,
            fallback_provider_id=fallback_provider_id,
            fallback_model_name=self.fallback_model.text().strip(),
            local_only_mode=self.local_only_mode.isChecked(),
            cloud_consent_granted=self.cloud_consent.isChecked(),
            ollama_base_url=self._endpoint_values["ollama"],
            lmstudio_base_url=self._endpoint_values["lmstudio"],
            llamacpp_base_url=self._endpoint_values["llamacpp"],
            custom_base_url=self._endpoint_values["custom"],
        )

    @Slot(object)
    def update_runtime_status(self, status: RuntimeStatus) -> None:
        provider_id = self._current_provider_id()
        if not status.available:
            self.runtime_status.setText(
                f"{provider_id} is unavailable. Rule-based classification remains "
                "available; no activity is sent to another service."
            )
        elif not status.models:
            self.runtime_status.setText(
                f"{provider_id} {status.version} is running, but no models were "
                "reported. No model will be downloaded."
            )
        else:
            message = (
                f"{provider_id} {status.version} is running. "
                f"{len(status.models)} model(s) discovered."
            )
            if status.loaded_models:
                loaded = ", ".join(
                    f"{model.name} ({self._format_size(model.size_bytes)} total, "
                    f"{self._format_size(model.vram_bytes)} VRAM)"
                    for model in status.loaded_models
                )
                message += f" Loaded: {loaded}."
            self.runtime_status.setText(message)
        self._populate_models(status)

    def _populate_models(self, status: RuntimeStatus) -> None:
        selected = self._selected_model
        current = self.model.currentData()
        if isinstance(current, str) and current.strip():
            selected = current.strip()
        self._selected_model = selected
        self.model.clear()
        for model in status.models:
            self.model.addItem(
                f"{model.name} ({self._format_size(model.size_bytes)})",
                model.name,
            )
        if not any(model.name == selected for model in status.models):
            self.model.addItem(f"{selected} (not installed)", selected)
        index = self.model.findData(selected)
        if index >= 0:
            self.model.setCurrentIndex(index)

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        if size_bytes <= 0:
            return "size unavailable"
        gibibytes = size_bytes / (1024**3)
        return f"{gibibytes:.1f} GB"
