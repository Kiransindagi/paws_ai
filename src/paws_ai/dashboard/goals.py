"""Lightweight daily goals and focus-target persistence using QSettings.

Stores user goals outside SQLite so no database schema migration is required
and no sensitive activity content is mixed with user-authored plans.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict, dataclass
from datetime import date

from PySide6.QtCore import QSettings

logger = logging.getLogger(__name__)

_KEY_GOALS = "dashboard/goals"
_KEY_FOCUS_TARGET = "dashboard/dailyFocusTargetMinutes"
DEFAULT_FOCUS_TARGET_MINUTES = 180
MIN_FOCUS_TARGET_MINUTES = 15
MAX_FOCUS_TARGET_MINUTES = 720


@dataclass(frozen=True)
class DailyGoal:
    """Single user-authored daily productivity goal."""

    id: str
    title: str
    target_minutes: int
    completed: bool
    created_date: str


class DailyGoalStore:
    """Persists daily goals and daily focus targets in Qt QSettings."""

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings or QSettings("PAWS AI", "PAWS AI")

    def focus_target_minutes(self) -> int:
        raw = self._settings.value(_KEY_FOCUS_TARGET, DEFAULT_FOCUS_TARGET_MINUTES)
        if not isinstance(raw, (int, float, str)):
            return DEFAULT_FOCUS_TARGET_MINUTES
        try:
            minutes = int(raw)
        except ValueError:
            return DEFAULT_FOCUS_TARGET_MINUTES
        return max(MIN_FOCUS_TARGET_MINUTES, min(MAX_FOCUS_TARGET_MINUTES, minutes))

    def set_focus_target_minutes(self, minutes: int) -> int:
        clamped = max(MIN_FOCUS_TARGET_MINUTES, min(MAX_FOCUS_TARGET_MINUTES, int(minutes)))
        self._settings.setValue(_KEY_FOCUS_TARGET, clamped)
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            raise OSError(f"Could not save focus target: {self._settings.status()}")
        return clamped

    def load_all(self) -> list[DailyGoal]:
        raw = self._settings.value(_KEY_GOALS, "[]")
        if not isinstance(raw, str) or not raw.strip():
            return []
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Ignoring malformed stored daily goals.")
            return []
        if not isinstance(decoded, list):
            return []
        goals: list[DailyGoal] = []
        for item in decoded:
            if not isinstance(item, dict):
                continue
            goal_id = item.get("id")
            title = item.get("title")
            target = item.get("target_minutes", 30)
            completed = item.get("completed", False)
            created = item.get("created_date", "")
            if (
                not isinstance(goal_id, str)
                or not goal_id.strip()
                or not isinstance(title, str)
                or not title.strip()
                or not isinstance(created, str)
            ):
                continue
            try:
                target_minutes = max(5, min(720, int(target)))
            except (TypeError, ValueError):
                target_minutes = 30
            goals.append(
                DailyGoal(
                    id=goal_id.strip(),
                    title=title.strip()[:120],
                    target_minutes=target_minutes,
                    completed=bool(completed),
                    created_date=created.strip(),
                )
            )
        return goals

    def load_goals(self, for_date: date | None = None) -> list[DailyGoal]:
        goals = self.load_all()
        if for_date is None:
            return goals
        date_str = for_date.isoformat()
        return [goal for goal in goals if goal.created_date == date_str]

    def save_goals(self, goals: list[DailyGoal]) -> None:
        payload = json.dumps([asdict(goal) for goal in goals], ensure_ascii=False)
        self._settings.setValue(_KEY_GOALS, payload)
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            raise OSError(f"Could not save daily goals: {self._settings.status()}")

    def add_goal(
        self,
        title: str,
        target_minutes: int = 30,
        *,
        for_date: date | None = None,
    ) -> DailyGoal:
        clean_title = " ".join(title.split())[:120]
        if not clean_title:
            raise ValueError("Goal title cannot be empty.")
        clamped_target = max(5, min(720, int(target_minutes)))
        created = (for_date or date.today()).isoformat()
        goal = DailyGoal(
            id=uuid.uuid4().hex[:12],
            title=clean_title,
            target_minutes=clamped_target,
            completed=False,
            created_date=created,
        )
        goals = self.load_all()
        goals.append(goal)
        self.save_goals(goals)
        return goal

    def toggle_goal(self, goal_id: str) -> DailyGoal | None:
        goals = self.load_all()
        updated: DailyGoal | None = None
        new_goals: list[DailyGoal] = []
        for goal in goals:
            if goal.id == goal_id:
                updated = DailyGoal(
                    id=goal.id,
                    title=goal.title,
                    target_minutes=goal.target_minutes,
                    completed=not goal.completed,
                    created_date=goal.created_date,
                )
                new_goals.append(updated)
            else:
                new_goals.append(goal)
        if updated is not None:
            self.save_goals(new_goals)
        return updated

    def remove_goal(self, goal_id: str) -> bool:
        goals = self.load_all()
        remaining = [goal for goal in goals if goal.id != goal_id]
        if len(remaining) == len(goals):
            return False
        self.save_goals(remaining)
        return True
