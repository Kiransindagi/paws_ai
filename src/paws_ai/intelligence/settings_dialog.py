from dataclasses import replace

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)

from paws_ai.intelligence.providers.ollama import RuntimeStatus
from paws_ai.intelligence.settings import LocalAISettings


class LocalAISettingsDialog(QDialog):
    def __init__(
        self,
        preferences: LocalAISettings,
        runtime_status: RuntimeStatus,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._initial_preferences = preferences
        self.setWindowTitle("Local AI settings")
        self.setMinimumWidth(420)

        form = QFormLayout()
        self.local_ai_enabled = QCheckBox(
            "Use local Ollama classification",
            self,
        )
        self.local_ai_enabled.setChecked(preferences.local_ai_enabled)
        form.addRow("Local AI", self.local_ai_enabled)

        self.model = QComboBox(self)
        self.model.setAccessibleName("Local Ollama model")
        self._selected_model = preferences.model_name
        form.addRow("Installed model", self.model)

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

        self.runtime_status = QLabel(self)
        self.runtime_status.setWordWrap(True)
        self.runtime_status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        privacy_note = QLabel(
            "Monitoring must also be enabled separately. Screenshots are never "
            "sent to Ollama; only bounded text and window metadata are used. "
            "Ollama and the selected model must already be installed locally. "
            "PAWS AI does not download models.",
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
        layout.addWidget(self.runtime_status)
        layout.addWidget(privacy_note)
        layout.addWidget(buttons)
        self.update_runtime_status(runtime_status)

    def preferences(self) -> LocalAISettings:
        model_name = self.model.currentData()
        if not isinstance(model_name, str) or not model_name.strip():
            model_name = "qwen3:8b"
        return replace(
            self._initial_preferences,
            local_ai_enabled=self.local_ai_enabled.isChecked(),
            model_name=model_name,
            inference_interval_seconds=self.inference_interval.value(),
            confidence_threshold=self.confidence_threshold.value(),
            ocr_classification_enabled=self.ocr_classification.isChecked(),
            activity_insights_enabled=self.activity_insights.isChecked(),
        )

    @Slot(object)
    def update_runtime_status(self, status: RuntimeStatus) -> None:
        if not status.available:
            self.runtime_status.setText(
                "Ollama is unavailable. Rule-based classification remains "
                "available; no activity is sent to another service."
            )
        elif not status.models:
            self.runtime_status.setText(
                f"Ollama {status.version} is running, but no local models are "
                "installed. No model will be downloaded."
            )
        else:
            message = (
                f"Ollama {status.version} is running. "
                f"{len(status.models)} installed model(s) discovered."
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
        if isinstance(current, str):
            selected = current
        self._selected_model = selected
        self.model.clear()
        for model in status.models:
            self.model.addItem(
                f"{model.name} ({self._format_size(model.size_bytes)})",
                model.name,
            )
        if not any(model.name == selected for model in status.models):
            self.model.addItem(f"{selected} (not installed)", selected)
        self.model.setCurrentIndex(self.model.findData(selected))

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        if size_bytes <= 0:
            return "size unavailable"
        gibibytes = size_bytes / (1024**3)
        return f"{gibibytes:.1f} GB"
