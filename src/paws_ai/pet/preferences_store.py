import logging

from PySide6.QtCore import QSettings

from paws_ai.pet.preferences import Personality, PetPreferences

logger = logging.getLogger(__name__)


class PetPreferencesStore:
    """Persist companion preferences separately from environment configuration."""

    _KEYS = {
        "personality": "pet/personality",
        "autonomous_behavior_enabled": "pet/autonomousBehaviorEnabled",
        "cursor_interaction_enabled": "pet/cursorInteractionEnabled",
        "animation_frequency": "pet/animationFrequency",
        "movement_frequency": "pet/movementFrequency",
        "sleep_enabled": "pet/sleepEnabled",
        "interaction_sensitivity": "pet/interactionSensitivity",
        "pet_enabled": "pet/enabled",
    }

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings or QSettings("PAWS AI", "PAWS AI")

    def load(self) -> PetPreferences:
        defaults = PetPreferences()
        raw_personality = self._settings.value(
            self._KEYS["personality"],
            defaults.personality.value,
        )
        try:
            personality = Personality(str(raw_personality))
        except ValueError:
            logger.warning(
                "Ignoring invalid stored pet personality: %r",
                raw_personality,
            )
            personality = defaults.personality

        return PetPreferences(
            personality=personality,
            autonomous_behavior_enabled=self._read_bool(
                "autonomous_behavior_enabled",
                defaults.autonomous_behavior_enabled,
            ),
            cursor_interaction_enabled=self._read_bool(
                "cursor_interaction_enabled",
                defaults.cursor_interaction_enabled,
            ),
            animation_frequency=self._read_int(
                "animation_frequency",
                defaults.animation_frequency,
            ),
            movement_frequency=self._read_int(
                "movement_frequency",
                defaults.movement_frequency,
            ),
            sleep_enabled=self._read_bool(
                "sleep_enabled",
                defaults.sleep_enabled,
            ),
            interaction_sensitivity=self._read_int(
                "interaction_sensitivity",
                defaults.interaction_sensitivity,
            ),
            pet_enabled=self._read_bool(
                "pet_enabled",
                defaults.pet_enabled,
            ),
        )

    def save(self, preferences: PetPreferences) -> None:
        values = {
            "personality": preferences.personality.value,
            "autonomous_behavior_enabled": preferences.autonomous_behavior_enabled,
            "cursor_interaction_enabled": preferences.cursor_interaction_enabled,
            "animation_frequency": preferences.animation_frequency,
            "movement_frequency": preferences.movement_frequency,
            "sleep_enabled": preferences.sleep_enabled,
            "interaction_sensitivity": preferences.interaction_sensitivity,
            "pet_enabled": preferences.pet_enabled,
        }
        for name, value in values.items():
            self._settings.setValue(self._KEYS[name], value)
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            raise OSError(f"Could not persist pet preferences: {self._settings.status()}")

    def _read_bool(self, name: str, default: bool) -> bool:
        value = self._settings.value(self._KEYS[name], default)
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in ("true", "1", "yes", "on"):
                return True
            if normalized in ("false", "0", "no", "off"):
                return False
        logger.warning("Ignoring invalid stored setting %s: %r", name, value)
        return default

    def _read_int(self, name: str, default: int) -> int:
        value = self._settings.value(self._KEYS[name], default)
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            logger.warning("Ignoring invalid stored setting %s: %r", name, value)
            return default
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            logger.warning("Ignoring invalid stored setting %s: %r", name, value)
            return default
        if not 0 <= parsed <= 100:
            logger.warning(
                "Ignoring out-of-range stored setting %s: %r",
                name,
                value,
            )
            return default
        return parsed
