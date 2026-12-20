import json
import math
import sqlite3
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from paws_ai.monitoring.capture.app_identity import resolve_application_identity
from paws_ai.monitoring.models import ActivityObservation

_SCHEMA_VERSION = 5
_V4_OBSERVATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("classification_source", "TEXT NOT NULL DEFAULT 'rules'"),
    ("classification_reason", "TEXT NOT NULL DEFAULT ''"),
    ("classification_evidence", "TEXT NOT NULL DEFAULT ''"),
    ("secondary_category", "TEXT NOT NULL DEFAULT ''"),
    ("learning_mode", "TEXT NOT NULL DEFAULT ''"),
    ("topic", "TEXT NOT NULL DEFAULT ''"),
)
_V5_OBSERVATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("process_id", "INTEGER NOT NULL DEFAULT 0"),
    ("domain", "TEXT NOT NULL DEFAULT ''"),
    ("page_title", "TEXT NOT NULL DEFAULT ''"),
    ("browser_context_source", "TEXT NOT NULL DEFAULT ''"),
    ("activity_label", "TEXT NOT NULL DEFAULT ''"),
)
_DETAIL_RETENTION = timedelta(hours=24)
_SUMMARY_RETENTION = timedelta(days=40)


@dataclass(frozen=True)
class DailySummary:
    summary_date: date
    generated_at: datetime
    total_active_usage_seconds: float
    total_idle_seconds: float
    category_durations_seconds: dict[str, float]
    observation_count: int
    payload: dict[str, object]
    summary_retention: timedelta = _SUMMARY_RETENTION

    @property
    def expires_at(self) -> datetime:
        return self.generated_at + self.summary_retention


class ActivityStore:
    """SQLite storage for short-lived observations and 40-day daily summaries."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if version > _SCHEMA_VERSION:
                raise RuntimeError(
                    f"Activity database schema {version} is newer than supported "
                    f"schema {_SCHEMA_VERSION}."
                )
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS activity_observations (
                    id INTEGER PRIMARY KEY,
                    observed_at_utc TEXT NOT NULL,
                    local_date TEXT NOT NULL,
                    application TEXT NOT NULL,
                    process_name TEXT NOT NULL,
                    window_title TEXT NOT NULL,
                    ocr_text TEXT,
                    activity_category TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    ocr_confidence REAL NOT NULL DEFAULT 0.0,
                    duration_seconds REAL NOT NULL,
                    is_idle INTEGER NOT NULL,
                    screen_changed INTEGER NOT NULL,
                    ocr_suppressed_sensitive INTEGER NOT NULL,
                    classification_source TEXT NOT NULL DEFAULT 'rules',
                    classification_reason TEXT NOT NULL DEFAULT '',
                    classification_evidence TEXT NOT NULL DEFAULT '',
                    secondary_category TEXT NOT NULL DEFAULT '',
                    learning_mode TEXT NOT NULL DEFAULT '',
                    topic TEXT NOT NULL DEFAULT '',
                    process_id INTEGER NOT NULL DEFAULT 0,
                    domain TEXT NOT NULL DEFAULT '',
                    page_title TEXT NOT NULL DEFAULT '',
                    browser_context_source TEXT NOT NULL DEFAULT '',
                    activity_label TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_observations_time
                    ON activity_observations(observed_at_utc);
                CREATE INDEX IF NOT EXISTS idx_observations_date
                    ON activity_observations(local_date);
                CREATE INDEX IF NOT EXISTS idx_observations_application
                    ON activity_observations(application, observed_at_utc);
                CREATE TABLE IF NOT EXISTS daily_summaries (
                    summary_date TEXT PRIMARY KEY,
                    generated_at_utc TEXT NOT NULL,
                    expires_at_utc TEXT NOT NULL,
                    total_active_usage_seconds REAL NOT NULL,
                    total_idle_seconds REAL NOT NULL,
                    category_durations_json TEXT NOT NULL,
                    observation_count INTEGER NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_summaries_expiration
                    ON daily_summaries(expires_at_utc);
                CREATE TABLE IF NOT EXISTS summary_jobs (
                    summary_date TEXT PRIMARY KEY,
                    status TEXT NOT NULL CHECK (
                        status IN ('pending', 'running', 'completed', 'failed')
                    ),
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error_type TEXT,
                    retry_after_utc TEXT,
                    updated_at_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memory_embeddings (
                    memory_id TEXT PRIMARY KEY,
                    memory_type TEXT NOT NULL CHECK (
                        memory_type IN (
                            'daily_summary',
                            'work_session',
                            'focus_pattern',
                            'distraction_pattern',
                            'goal_context',
                            'recommendation_outcome'
                        )
                    ),
                    memory_date TEXT NOT NULL,
                    content_hash TEXT NOT NULL UNIQUE,
                    abstract TEXT NOT NULL,
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    embedding_blob BLOB,
                    embedding_dimension INTEGER NOT NULL DEFAULT 0,
                    embedding_model TEXT NOT NULL DEFAULT '',
                    provider_id TEXT NOT NULL DEFAULT '',
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL,
                    expires_at_utc TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_memory_date
                    ON memory_embeddings(memory_date);
                CREATE INDEX IF NOT EXISTS idx_memory_type_date
                    ON memory_embeddings(memory_type, memory_date);
                CREATE INDEX IF NOT EXISTS idx_memory_expires
                    ON memory_embeddings(expires_at_utc);
                CREATE INDEX IF NOT EXISTS idx_memory_provider_dim
                    ON memory_embeddings(provider_id, embedding_dimension);
                """
            )
            if version < _SCHEMA_VERSION:
                columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(activity_observations)"
                    ).fetchall()
                }
                if version == 1 and "ocr_confidence" not in columns:
                    connection.execute(
                        """
                        ALTER TABLE activity_observations
                        ADD COLUMN ocr_confidence REAL NOT NULL DEFAULT 0.0
                        """
                    )
                for col_name, col_def in (*_V4_OBSERVATION_COLUMNS, *_V5_OBSERVATION_COLUMNS):
                    if col_name not in columns:
                        connection.execute(
                            f"ALTER TABLE activity_observations ADD COLUMN {col_name} {col_def}"
                        )
            connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    def add_observation(self, observation: ActivityObservation) -> int:
        local_time = observation.observed_at.astimezone()
        observed_at_utc = self._utc_text(observation.observed_at)
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO activity_observations (
                    observed_at_utc, local_date, application, process_name,
                    window_title, ocr_text, activity_category, confidence,
                    ocr_confidence, duration_seconds, is_idle, screen_changed,
                    ocr_suppressed_sensitive, classification_source,
                    classification_reason, classification_evidence,
                    secondary_category, learning_mode, topic,
                    process_id, domain, page_title, browser_context_source,
                    activity_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    observed_at_utc,
                    local_time.date().isoformat(),
                    observation.application,
                    observation.process_name,
                    observation.window_title,
                    observation.ocr_text,
                    observation.activity_category,
                    observation.confidence,
                    observation.ocr_confidence,
                    observation.duration_seconds,
                    int(observation.is_idle),
                    int(observation.screen_changed),
                    int(observation.ocr_suppressed_sensitive),
                    observation.classification_source,
                    observation.classification_reason,
                    json.dumps(list(observation.classification_evidence), ensure_ascii=True),
                    observation.secondary_category,
                    observation.learning_mode,
                    observation.topic,
                    int(observation.process_id),
                    observation.domain.strip().casefold()[:200],
                    observation.page_title.strip()[:300],
                    observation.browser_context_source.strip()[:32],
                    observation.activity_label.strip()[:160],
                ),
            )
            rowid = cursor.lastrowid
            if rowid is None:
                raise sqlite3.DatabaseError("SQLite insert did not return a row ID.")
            return int(rowid)

    def update_classification(
        self,
        observation_id: int,
        category: str,
        confidence: float,
        *,
        source: str = "rules",
        reason: str = "",
        evidence: tuple[str, ...] = (),
        secondary_category: str = "",
        learning_mode: str = "",
        topic: str = "",
        domain: str | None = None,
        activity_label: str = "",
    ) -> bool:
        if observation_id <= 0:
            raise ValueError("Observation ID must be positive.")
        if not category.strip():
            raise ValueError("Activity category cannot be empty.")
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not math.isfinite(confidence)
            or not 0.0 <= confidence <= 1.0
        ):
            raise ValueError("Activity confidence must be between zero and one.")
        evidence_json = json.dumps(list(evidence[:8]), ensure_ascii=True)
        clean_domain = domain.strip().casefold()[:200] if isinstance(domain, str) else ""
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE activity_observations
                SET activity_category = ?, confidence = ?,
                    classification_source = ?, classification_reason = ?,
                    classification_evidence = ?, secondary_category = ?,
                    learning_mode = ?, topic = ?,
                    domain = CASE WHEN ? != '' THEN ? ELSE domain END,
                    activity_label = ?
                WHERE id = ?
                """,
                (
                    category,
                    float(confidence),
                    source.strip() or "rules",
                    reason.strip()[:300],
                    evidence_json,
                    secondary_category.strip()[:64],
                    learning_mode.strip()[:32],
                    topic.strip()[:80],
                    clean_domain,
                    clean_domain,
                    activity_label.strip()[:160],
                    observation_id,
                ),
            )
            return cursor.rowcount == 1

    def reclassify_unknown_observations(
        self,
        classifier_fn: Callable[[ActivityObservation], Any],
        *,
        limit: int = 1000,
    ) -> int:
        """Re-evaluate stale rule-based ``unknown`` observations with updated rules.

        Preserves idle, sensitive-OCR-suppressed, and empty-title rows untouched.
        Never copies raw window titles into ``activity_label`` or evidence.
        """
        bounded_limit = max(1, min(int(limit), 5000))
        with self._connect(write=False) as connection:
            rows = connection.execute(
                """
                SELECT id, observed_at_utc, application, process_name, window_title,
                       ocr_text, activity_category, confidence, ocr_confidence,
                       duration_seconds, is_idle, screen_changed,
                       ocr_suppressed_sensitive, classification_source,
                       classification_reason, classification_evidence,
                       secondary_category, learning_mode, topic,
                       process_id, domain, page_title, browser_context_source,
                       activity_label
                FROM activity_observations
                WHERE activity_category = 'unknown'
                  AND classification_source = 'rules'
                  AND is_idle = 0
                  AND ocr_suppressed_sensitive = 0
                  AND TRIM(window_title) != ''
                ORDER BY id DESC
                LIMIT ?
                """,
                (bounded_limit,),
            ).fetchall()

        if not rows:
            return 0

        updates: list[tuple[object, ...]] = []
        for row in rows:
            raw_ev = row["classification_evidence"]
            try:
                parsed_ev = json.loads(raw_ev) if raw_ev else []
                evidence = (
                    tuple(str(item) for item in parsed_ev if isinstance(item, str))
                    if isinstance(parsed_ev, list)
                    else ()
                )
            except (TypeError, ValueError):
                evidence = ()
            obs = ActivityObservation(
                observed_at=datetime.fromisoformat(row["observed_at_utc"]),
                application=row["application"],
                process_name=row["process_name"],
                window_title=row["window_title"],
                ocr_text=row["ocr_text"],
                activity_category=row["activity_category"],
                confidence=row["confidence"],
                ocr_confidence=row["ocr_confidence"],
                duration_seconds=row["duration_seconds"],
                is_idle=bool(row["is_idle"]),
                screen_changed=bool(row["screen_changed"]),
                ocr_suppressed_sensitive=bool(row["ocr_suppressed_sensitive"]),
                classification_source=row["classification_source"] or "rules",
                classification_reason=row["classification_reason"] or "",
                classification_evidence=evidence,
                secondary_category=row["secondary_category"] or "",
                learning_mode=row["learning_mode"] or "",
                topic=row["topic"] or "",
                process_id=int(row["process_id"] or 0),
                domain=row["domain"] or "",
                page_title=row["page_title"] or "",
                browser_context_source=row["browser_context_source"] or "",
                activity_label=row["activity_label"] or "",
            )
            result = classifier_fn(obs)
            cat_value = result.category.value
            if cat_value == "unknown":
                continue

            current_app = (row["application"] or "").strip()
            proc_name = (row["process_name"] or current_app).strip()
            new_app = current_app
            if not current_app or current_app.casefold().endswith(".exe"):
                new_app = resolve_application_identity(
                    proc_name,
                    window_title=row["window_title"] or "",
                )
            clean_domain = (result.domain or obs.domain or "").strip().casefold()[:200]
            evidence_json = json.dumps(list(result.evidence[:8]), ensure_ascii=True)
            updates.append(
                (
                    new_app,
                    cat_value,
                    float(result.confidence),
                    result.reason.strip()[:300],
                    evidence_json,
                    result.secondary_category.strip()[:64],
                    result.learning_mode.strip()[:32],
                    result.topic.strip()[:80],
                    clean_domain,
                    clean_domain,
                    result.activity_label.strip()[:160],
                    int(row["id"]),
                )
            )

        if not updates:
            return 0

        with self._connect() as connection:
            connection.executemany(
                """
                UPDATE activity_observations
                SET application = ?,
                    activity_category = ?,
                    confidence = ?,
                    classification_reason = ?,
                    classification_evidence = ?,
                    secondary_category = ?,
                    learning_mode = ?,
                    topic = ?,
                    domain = CASE WHEN ? != '' THEN ? ELSE domain END,
                    activity_label = ?
                WHERE id = ?
                """,
                updates,
            )
        return len(updates)

    def recover_unfinished_jobs(self, today: date, now: datetime) -> None:
        now_text = self._utc_text(now)
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE summary_jobs
                SET status = 'pending', retry_after_utc = NULL, updated_at_utc = ?
                WHERE status IN ('running', 'failed')
                """,
                (now_text,),
            )
            self._enqueue_completed_days(connection, today, now_text)

    def enqueue_completed_days(self, today: date, now: datetime) -> None:
        with self._connect() as connection:
            self._enqueue_completed_days(
                connection,
                today,
                self._utc_text(now),
            )

    @staticmethod
    def _enqueue_completed_days(
        connection: sqlite3.Connection,
        today: date,
        now_text: str,
    ) -> None:
        rows = connection.execute(
            """
            SELECT DISTINCT local_date
            FROM activity_observations
            WHERE local_date < ?
            """,
            (today.isoformat(),),
        ).fetchall()
        connection.executemany(
            """
            INSERT OR IGNORE INTO summary_jobs (summary_date, status, updated_at_utc)
            VALUES (?, 'pending', ?)
            """,
            ((row["local_date"], now_text) for row in rows),
        )

    def pending_summary_dates(self, now: datetime) -> list[date]:
        now_text = self._utc_text(now)
        with self._connect(write=False) as connection:
            rows = connection.execute(
                """
                SELECT summary_date
                FROM summary_jobs
                WHERE status = 'pending'
                   OR (status = 'failed' AND retry_after_utc <= ?)
                ORDER BY summary_date
                """,
                (now_text,),
            ).fetchall()
        return [date.fromisoformat(row["summary_date"]) for row in rows]

    def has_daily_summary(self, summary_date: date) -> bool:
        with self._connect(write=False) as connection:
            row = connection.execute(
                "SELECT 1 FROM daily_summaries WHERE summary_date = ?",
                (summary_date.isoformat(),),
            ).fetchone()
        return row is not None

    def mark_summary_completed(self, summary_date: date, now: datetime) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE summary_jobs
                SET status = 'completed', last_error_type = NULL,
                    retry_after_utc = NULL, updated_at_utc = ?
                WHERE summary_date = ?
                """,
                (self._utc_text(now), summary_date.isoformat()),
            )

    def mark_summary_running(self, summary_date: date, now: datetime) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE summary_jobs
                SET status = 'running', attempts = attempts + 1,
                    retry_after_utc = NULL, updated_at_utc = ?
                WHERE summary_date = ?
                """,
                (self._utc_text(now), summary_date.isoformat()),
            )

    def observations_for_date(self, summary_date: date) -> list[ActivityObservation]:
        with self._connect(write=False) as connection:
            rows = connection.execute(
                """
                SELECT observed_at_utc, application, process_name, window_title,
                       ocr_text, activity_category, confidence, ocr_confidence,
                       duration_seconds,
                       is_idle, screen_changed, ocr_suppressed_sensitive,
                       classification_source, classification_reason,
                       classification_evidence, secondary_category,
                       learning_mode, topic,
                       process_id, domain, page_title, browser_context_source,
                       activity_label
                FROM activity_observations
                WHERE local_date = ?
                ORDER BY observed_at_utc
                """,
                (summary_date.isoformat(),),
            ).fetchall()
        observations: list[ActivityObservation] = []
        for row in rows:
            raw_ev = row["classification_evidence"]
            try:
                parsed_ev = json.loads(raw_ev) if raw_ev else []
                evidence = (
                    tuple(str(item) for item in parsed_ev if isinstance(item, str))
                    if isinstance(parsed_ev, list)
                    else ()
                )
            except (TypeError, ValueError):
                evidence = ()
            observations.append(
                ActivityObservation(
                    observed_at=datetime.fromisoformat(row["observed_at_utc"]),
                    application=row["application"],
                    process_name=row["process_name"],
                    window_title=row["window_title"],
                    ocr_text=row["ocr_text"],
                    activity_category=row["activity_category"],
                    confidence=row["confidence"],
                    ocr_confidence=row["ocr_confidence"],
                    duration_seconds=row["duration_seconds"],
                    is_idle=bool(row["is_idle"]),
                    screen_changed=bool(row["screen_changed"]),
                    ocr_suppressed_sensitive=bool(row["ocr_suppressed_sensitive"]),
                    classification_source=row["classification_source"] or "rules",
                    classification_reason=row["classification_reason"] or "",
                    classification_evidence=evidence,
                    secondary_category=row["secondary_category"] or "",
                    learning_mode=row["learning_mode"] or "",
                    topic=row["topic"] or "",
                    process_id=int(row["process_id"] or 0),
                    domain=row["domain"] or "",
                    page_title=row["page_title"] or "",
                    browser_context_source=row["browser_context_source"] or "",
                    activity_label=row["activity_label"] or "",
                )
            )
        return observations

    def commit_daily_summary(self, summary: DailySummary) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO daily_summaries (
                    summary_date, generated_at_utc, expires_at_utc,
                    total_active_usage_seconds, total_idle_seconds,
                    category_durations_json, observation_count, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    summary.summary_date.isoformat(),
                    self._utc_text(summary.generated_at),
                    self._utc_text(summary.expires_at),
                    summary.total_active_usage_seconds,
                    summary.total_idle_seconds,
                    json.dumps(summary.category_durations_seconds, sort_keys=True),
                    summary.observation_count,
                    json.dumps(summary.payload, sort_keys=True, ensure_ascii=False),
                ),
            )
            connection.execute(
                """
                UPDATE summary_jobs
                SET status = 'completed', last_error_type = NULL,
                    retry_after_utc = NULL, updated_at_utc = ?
                WHERE summary_date = ?
                """,
                (self._utc_text(summary.generated_at), summary.summary_date.isoformat()),
            )

    def mark_summary_failed(
        self,
        summary_date: date,
        error_type: str,
        now: datetime,
        retry_after: datetime,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE summary_jobs
                SET status = 'failed', last_error_type = ?,
                    retry_after_utc = ?, updated_at_utc = ?
                WHERE summary_date = ?
                """,
                (
                    error_type,
                    self._utc_text(retry_after),
                    self._utc_text(now),
                    summary_date.isoformat(),
                ),
            )

    def delete_expired_observations(self, cutoff: datetime) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM activity_observations
                WHERE observed_at_utc <= ?
                  AND EXISTS (
                      SELECT 1 FROM summary_jobs
                      WHERE summary_jobs.summary_date =
                            activity_observations.local_date
                        AND summary_jobs.status = 'completed'
                  )
                """,
                (self._utc_text(cutoff),),
            )
            return cursor.rowcount

    def delete_expired_summaries(self, now: datetime) -> int:
        now_text = self._utc_text(now)
        with self._connect() as connection:
            expired_dates = [
                row["summary_date"]
                for row in connection.execute(
                    "SELECT summary_date FROM daily_summaries WHERE expires_at_utc <= ?",
                    (now_text,),
                ).fetchall()
            ]
            cursor = connection.execute(
                "DELETE FROM daily_summaries WHERE expires_at_utc <= ?",
                (now_text,),
            )
            if expired_dates:
                placeholders = ",".join("?" for _ in expired_dates)
                connection.execute(
                    f"DELETE FROM memory_embeddings WHERE memory_date IN ({placeholders})",
                    expired_dates,
                )
            return cursor.rowcount

    def delete_expired_memories(self, now: datetime) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM memory_embeddings WHERE expires_at_utc <= ?",
                (self._utc_text(now),),
            )
            return cursor.rowcount

    def delete_expired_jobs(self, cutoff: datetime) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM summary_jobs
                WHERE status = 'completed' AND updated_at_utc < ?
                """,
                (self._utc_text(cutoff),),
            )
            return cursor.rowcount

    def next_maintenance_deadline(
        self,
        now: datetime,
        detail_retention: timedelta = _DETAIL_RETENTION,
    ) -> datetime | None:
        candidates: list[datetime] = []
        with self._connect(write=False) as connection:
            # Only observations whose day has a committed summary are ever
            # deleted. Counting unsummarized days here would keep the deadline
            # in the past and make the maintenance loop spin.
            oldest_observation = connection.execute(
                """
                SELECT MIN(o.observed_at_utc)
                FROM activity_observations AS o
                JOIN summary_jobs AS j ON j.summary_date = o.local_date
                WHERE j.status = 'completed'
                """
            ).fetchone()[0]
            next_summary_expiry = connection.execute(
                "SELECT MIN(expires_at_utc) FROM daily_summaries"
            ).fetchone()[0]
            next_memory_expiry = connection.execute(
                "SELECT MIN(expires_at_utc) FROM memory_embeddings"
            ).fetchone()[0]
            next_retry = connection.execute(
                """
                SELECT MIN(retry_after_utc)
                FROM summary_jobs
                WHERE status = 'failed' AND retry_after_utc IS NOT NULL
                """
            ).fetchone()[0]
            has_pending_jobs = connection.execute(
                "SELECT 1 FROM summary_jobs WHERE status = 'pending' LIMIT 1"
            ).fetchone()

        if oldest_observation is not None:
            candidates.append(datetime.fromisoformat(oldest_observation) + detail_retention)
        if next_summary_expiry is not None:
            candidates.append(datetime.fromisoformat(next_summary_expiry))
        if next_memory_expiry is not None:
            candidates.append(datetime.fromisoformat(next_memory_expiry))
        if next_retry is not None:
            candidates.append(datetime.fromisoformat(next_retry))
        if has_pending_jobs is not None:
            candidates.append(now)
        return min(candidates) if candidates else None

    def observation_count(self) -> int:
        with self._connect(write=False) as connection:
            return int(
                connection.execute("SELECT COUNT(*) FROM activity_observations").fetchone()[0]
            )

    def get_summary(self, summary_date: date) -> dict[str, object] | None:
        with self._connect(write=False) as connection:
            row = connection.execute(
                """
                SELECT payload_json FROM daily_summaries WHERE summary_date = ?
                """,
                (summary_date.isoformat(),),
            ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload_json"])
        return payload if isinstance(payload, dict) else None

    def list_summary_dates(self, limit: int = 40) -> list[date]:
        with self._connect(write=False) as connection:
            rows = connection.execute(
                """
                SELECT summary_date FROM daily_summaries
                ORDER BY summary_date DESC LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        return [date.fromisoformat(row["summary_date"]) for row in rows]

    def delete_day(self, summary_date: date) -> dict[str, int]:
        """Delete one local day's observations, summary, job, and memories."""
        day_text = summary_date.isoformat()
        with self._connect() as connection:
            observations = connection.execute(
                "DELETE FROM activity_observations WHERE local_date = ?",
                (day_text,),
            ).rowcount
            summaries = connection.execute(
                "DELETE FROM daily_summaries WHERE summary_date = ?",
                (day_text,),
            ).rowcount
            jobs = connection.execute(
                "DELETE FROM summary_jobs WHERE summary_date = ?",
                (day_text,),
            ).rowcount
            connection.execute(
                "DELETE FROM memory_embeddings WHERE memory_date = ?",
                (day_text,),
            )
        return {"observations": observations, "summaries": summaries, "jobs": jobs}

    def delete_all_data(self) -> dict[str, int]:
        """Delete every observation, summary, job, and semantic memory."""
        with self._connect() as connection:
            jobs = connection.execute("DELETE FROM summary_jobs").rowcount
            observations = connection.execute("DELETE FROM activity_observations").rowcount
            summaries = connection.execute("DELETE FROM daily_summaries").rowcount
            memories = connection.execute("DELETE FROM memory_embeddings").rowcount
        return {
            "observations": observations,
            "summaries": summaries,
            "jobs": jobs,
            "memories": memories,
        }

    def table_columns(self, table_name: str) -> set[str]:
        if table_name not in {"activity_observations", "daily_summaries", "memory_embeddings"}:
            raise ValueError(f"Unknown activity table: {table_name}")
        with self._connect(write=False) as connection:
            rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
        return {row["name"] for row in rows}

    @contextmanager
    def _connect(self, *, write: bool = True) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(self.path, timeout=5.0)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA synchronous = NORMAL")
            if write:
                with connection:
                    yield connection
            else:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _utc_text(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Database timestamps must be timezone-aware.")
        return value.astimezone(UTC).isoformat(timespec="microseconds")
