"""Disposable-database tests verifying safe SQLite schema v2 -> v3 migration."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from paws_ai.intelligence.memory import (
    DimensionMismatchError,
    MemoryRecord,
    MemoryRepository,
    compute_content_hash,
)
from paws_ai.storage.database import ActivityStore

_V2_SCHEMA_SQL = """
CREATE TABLE activity_observations (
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
    ocr_suppressed_sensitive INTEGER NOT NULL
);
CREATE TABLE daily_summaries (
    summary_date TEXT PRIMARY KEY,
    generated_at_utc TEXT NOT NULL,
    expires_at_utc TEXT NOT NULL,
    total_active_usage_seconds REAL NOT NULL,
    total_idle_seconds REAL NOT NULL,
    category_durations_json TEXT NOT NULL,
    observation_count INTEGER NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE TABLE summary_jobs (
    summary_date TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('pending', 'running', 'completed', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error_type TEXT,
    retry_after_utc TEXT,
    updated_at_utc TEXT NOT NULL
);
PRAGMA user_version = 2;
"""


def _seed_v2_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(_V2_SCHEMA_SQL)
        conn.execute(
            """
            INSERT INTO activity_observations (
                observed_at_utc, local_date, application, process_name, window_title,
                ocr_text, activity_category, confidence, ocr_confidence, duration_seconds,
                is_idle, screen_changed, ocr_suppressed_sensitive
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "2026-12-17T09:00:00+00:00",
                "2026-12-17",
                "Editor.exe",
                "Editor.exe",
                "workspace",
                "sample text",
                "coding",
                0.91,
                0.97,
                600.0,
                0,
                1,
                0,
            ),
        )
        conn.execute(
            """
            INSERT INTO daily_summaries (
                summary_date, generated_at_utc, expires_at_utc, total_active_usage_seconds,
                total_idle_seconds, category_durations_json, observation_count, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "2026-12-10",
                "2026-12-10T20:00:00+00:00",
                "2027-01-19T20:00:00+00:00",
                3600.0,
                120.0,
                '{"coding": 3600.0}',
                12,
                '{"summary_date": "2026-12-10", "total_active_computer_usage_seconds": 3600.0}',
            ),
        )
        conn.execute(
            """
            INSERT INTO summary_jobs (
                summary_date, status, attempts, last_error_type, retry_after_utc, updated_at_utc
            ) VALUES ('2026-12-10', 'completed', 1, NULL, NULL, '2026-12-10T20:00:00+00:00')
            """
        )
        conn.commit()
    finally:
        conn.close()


class DatabaseMigrationV2ToV3Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "disposable_v2.sqlite3"
        _seed_v2_db(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_v2_to_v3_preserves_observations_summaries_jobs_and_adds_indexes(self) -> None:
        store = ActivityStore(self.db_path)
        store.initialize()

        conn = sqlite3.connect(self.db_path)
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 5)
            obs_cols = {
                row[1]
                for row in conn.execute("PRAGMA table_info(activity_observations)").fetchall()
            }
            for col in (
                "classification_source",
                "classification_reason",
                "classification_evidence",
                "secondary_category",
                "learning_mode",
                "topic",
                "process_id",
                "domain",
                "page_title",
                "browser_context_source",
                "activity_label",
            ):
                self.assertIn(col, obs_cols)
            indexes = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='index' AND tbl_name='memory_embeddings'"
                ).fetchall()
            }
            for expected in (
                "idx_memory_date",
                "idx_memory_type_date",
                "idx_memory_expires",
                "idx_memory_provider_dim",
            ):
                self.assertIn(expected, indexes)
            obs_row = conn.execute(
                "SELECT application, activity_category, ocr_confidence, duration_seconds "
                "FROM activity_observations"
            ).fetchone()
            self.assertEqual(obs_row, ("Editor.exe", "coding", 0.97, 600.0))
            job_row = conn.execute(
                "SELECT summary_date, status, attempts FROM summary_jobs"
            ).fetchone()
            self.assertEqual(job_row, ("2026-12-10", "completed", 1))
        finally:
            conn.close()

        summary = store.get_summary(date(2026, 12, 10))
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(summary["total_active_computer_usage_seconds"], 3600.0)

    def test_repeated_initialize_is_idempotent(self) -> None:
        store = ActivityStore(self.db_path)
        store.initialize()
        store.initialize()
        store.initialize()
        self.assertEqual(store.observation_count(), 1)
        self.assertIsNotNone(store.get_summary(date(2026, 12, 10)))
        self.assertIn("embedding_blob", store.table_columns("memory_embeddings"))

    def test_recovery_after_interrupted_partial_migration(self) -> None:
        # Simulate crash where memory_embeddings table exists but user_version stayed at 2.
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                """
                CREATE TABLE memory_embeddings (
                    memory_id TEXT PRIMARY KEY,
                    memory_type TEXT NOT NULL,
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
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

        store = ActivityStore(self.db_path)
        store.initialize()
        conn = sqlite3.connect(self.db_path)
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 5)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM activity_observations").fetchone()[0], 1
            )
        finally:
            conn.close()

    def test_backup_and_restore_parity_before_and_after_upgrade(self) -> None:
        backup_path = Path(self._tmp.name) / "backup_v2.sqlite3"
        src = sqlite3.connect(self.db_path)
        dst = sqlite3.connect(backup_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        upgraded = ActivityStore(self.db_path)
        upgraded.initialize()
        self.assertEqual(upgraded.observation_count(), 1)

        # Verify v2 backup remains untouched at user_version=2 and restores cleanly
        bconn = sqlite3.connect(backup_path)
        try:
            self.assertEqual(bconn.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(bconn.execute("SELECT COUNT(*) FROM daily_summaries").fetchone()[0], 1)
        finally:
            bconn.close()

    def test_post_migration_transaction_rollback_preserves_consistency(self) -> None:
        store = ActivityStore(self.db_path)
        store.initialize()
        repo = MemoryRepository(store)
        now = datetime.now(UTC)

        valid = MemoryRecord(
            memory_id="ok-1",
            memory_type="daily_summary",
            memory_date=date(2026, 12, 10),
            content_hash=compute_content_hash("daily_summary", date(2026, 12, 10), "Valid"),
            abstract="Valid",
            keywords=("valid",),
            metadata={},
            embedding=(1.0, 0.0, 0.0, 0.0),
            embedding_dimension=4,
            embedding_model="test-embed",
            provider_id="ollama",
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(days=40),
        )
        mismatched = MemoryRecord(
            memory_id="bad-1",
            memory_type="focus_pattern",
            memory_date=date(2026, 12, 11),
            content_hash=compute_content_hash("focus_pattern", date(2026, 12, 11), "Bad"),
            abstract="Bad",
            keywords=("bad",),
            metadata={},
            embedding=(1.0, 0.0),
            embedding_dimension=2,
            embedding_model="test-embed",
            provider_id="ollama",
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(days=40),
        )
        with self.assertRaises(DimensionMismatchError):
            repo.save_batch([valid, mismatched])
        self.assertEqual(repo.count_memories(), (0, 0))
        self.assertEqual(store.observation_count(), 1)

    def test_v4_to_v5_migration_preserves_existing_rows(self) -> None:
        v4_path = Path(self._tmp.name) / "disposable_v4.sqlite3"
        conn = sqlite3.connect(v4_path)
        try:
            conn.executescript(
                """
                CREATE TABLE activity_observations (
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
                    topic TEXT NOT NULL DEFAULT ''
                );
                INSERT INTO activity_observations (
                    observed_at_utc, local_date, application, process_name, window_title,
                    ocr_text, activity_category, confidence, ocr_confidence, duration_seconds,
                    is_idle, screen_changed, ocr_suppressed_sensitive, classification_source,
                    classification_reason, classification_evidence, secondary_category,
                    learning_mode, topic
                ) VALUES (
                    '2026-12-20T09:00:00+00:00', '2026-12-20', 'Microsoft Edge', 'msedge.exe',
                    'Python Tutorial - YouTube', NULL, 'learning', 0.86, 0.0, 600.0,
                    0, 1, 0, 'rules', 'Educational video cues.', '[]',
                    'educational_video', 'passive', 'Python'
                );
                PRAGMA user_version = 4;
                """
            )
            conn.commit()
        finally:
            conn.close()

        upgraded = ActivityStore(v4_path)
        upgraded.initialize()
        rows = upgraded.observations_for_date(date(2026, 12, 20))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].application, "Microsoft Edge")
        self.assertEqual(rows[0].activity_category, "learning")
        self.assertEqual(rows[0].domain, "")
        self.assertEqual(rows[0].process_id, 0)
        self.assertIn("activity_label", upgraded.table_columns("activity_observations"))


if __name__ == "__main__":
    unittest.main()
