"""Comprehensive unit & subsystem tests for Day 2 / Part 7 semantic memory."""

from __future__ import annotations

import math
import sqlite3
import tempfile
import time
import unittest
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from paws_ai.intelligence.analytics.engine import compute_daily_analytics
from paws_ai.intelligence.memory import (
    DimensionMismatchError,
    MemoryRecord,
    MemoryRepository,
    SemanticMemoryService,
    build_memories_from_daily_summary,
    compute_content_hash,
    is_sensitive_text,
    pack_embedding,
    unpack_embedding,
)
from paws_ai.intelligence.providers.base import (
    AIRequest,
    AIResponse,
    EmbeddingRequest,
    EmbeddingResponse,
    ModelInfo,
    ProviderCapabilities,
    ProviderHealth,
    ProviderUnavailableError,
)
from paws_ai.intelligence.providers.manager import AIProviderManager, ProviderPolicy
from paws_ai.intelligence.providers.resources import HardwareSnapshot
from paws_ai.intelligence.settings import LocalAISettings
from paws_ai.intelligence.summaries.builder import (
    SummaryPrompt,
    build_daily_summary,
    build_summary_with_optional_ai,
)
from paws_ai.monitoring.models import ActivityObservation
from paws_ai.storage.database import ActivityStore
from paws_ai.storage.retention import RetentionManager


class _InMemoryCredentialStore:
    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def get(self, provider: str) -> str | None:
        return self._data.get(provider.strip().lower())

    def set(self, provider: str, value: str) -> None:
        self._data[provider.strip().lower()] = value

    def delete(self, provider: str) -> None:
        self._data.pop(provider.strip().lower(), None)


def _deterministic_vec(text: str, dim: int = 8) -> tuple[float, ...]:
    """Deterministic unit vector keyed on simple productivity topics for testing."""
    folded = text.casefold()
    vec = [0.0] * dim
    if any(w in folded for w in ("coding", "software", "development", "session", "terminal")):
        vec[0] += 1.0
    if any(w in folded for w in ("research", "docs", "reading", "learning")):
        vec[1] += 1.0
    if any(w in folded for w in ("distraction", "unproductive", "entertainment", "youtube")):
        vec[2] += 1.0
    if any(w in folded for w in ("focus", "switch", "continuity", "peak")):
        vec[3] += 1.0
    if any(w in folded for w in ("cooking", "recipe", "garden", "vacation")):
        vec[4] += 1.0
    if sum(v * v for v in vec) == 0.0:
        vec[dim - 1] = 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    return tuple(v / norm for v in vec)


class _MockEmbeddingProvider:
    def __init__(
        self,
        provider_id: str,
        *,
        local: bool = True,
        requires_api_key: bool = False,
        supports_embeddings: bool = True,
        model_inventory: bool = True,
        models: tuple[ModelInfo, ...] = (
            ModelInfo(name="all-minilm", size_bytes=45_000_000, local=True),
        ),
        dim: int = 8,
        fail_with: Exception | None = None,
    ) -> None:
        self._provider_id = provider_id
        self._capabilities = ProviderCapabilities(
            text_generation=True,
            structured_json=True,
            embeddings=supports_embeddings,
            model_inventory=model_inventory,
            local_execution=local,
            requires_api_key=requires_api_key,
        )
        self._models = models
        self._dim = dim
        self._fail_with = fail_with
        self.embed_calls: list[EmbeddingRequest] = []

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._capabilities

    def check_health(self, *, timeout_seconds: float = 3.0) -> ProviderHealth:
        del timeout_seconds
        return ProviderHealth(provider_id=self._provider_id, available=True, models=self._models)

    def list_models(self, *, timeout_seconds: float = 3.0) -> tuple[ModelInfo, ...]:
        del timeout_seconds
        return self._models

    def generate(
        self,
        request: AIRequest,
        *,
        request_guard: Callable[[], bool] | None = None,
    ) -> AIResponse:
        del request_guard
        return AIResponse(
            text='{"achievements":["Good focus"],"potential_distractions":[],'
            '"productivity_patterns":[],"improvement_suggestions":[],'
            '"priorities_for_tomorrow":[]}',
            parsed_json={
                "achievements": ["Good focus"],
                "potential_distractions": [],
                "productivity_patterns": [],
                "improvement_suggestions": [],
                "priorities_for_tomorrow": [],
            },
            latency_seconds=0.01,
            provider_id=self._provider_id,
            model=request.model,
        )

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        self.embed_calls.append(request)
        if self._fail_with is not None:
            raise self._fail_with
        vectors = tuple(_deterministic_vec(text, self._dim) for text in request.texts)
        return EmbeddingResponse(
            vectors=vectors,
            dimensions=self._dim,
            provider_id=self._provider_id,
            model=request.model,
            latency_seconds=0.005,
        )

    def cancel_current_request(self) -> None:
        pass


def _make_summary(
    day: date,
    *,
    coding_s: float = 3600.0,
    unprod_s: float = 900.0,
    research_s: float = 1200.0,
    with_recommendations: bool = False,
):
    tz = UTC
    base = datetime(day.year, day.month, day.day, 9, 0, tzinfo=tz)
    obs: list[ActivityObservation] = []
    offset = 0
    if coding_s > 0:
        part = coding_s / 3.0
        for part_idx in range(3):
            obs.append(
                ActivityObservation(
                    observed_at=base + timedelta(minutes=offset + part_idx * 5),
                    application="Code.exe",
                    process_name="Code.exe",
                    window_title="SECRET_WINDOW_TITLE_NEVER_STORED",
                    ocr_text="RAW_OCR_NEVER_EMBEDDED",
                    activity_category="coding",
                    confidence=0.92,
                    duration_seconds=part,
                )
            )
        offset += 30
    if research_s > 0:
        obs.append(
            ActivityObservation(
                observed_at=base + timedelta(minutes=offset),
                application="browser.exe",
                process_name="browser.exe",
                window_title="DOCS",
                ocr_text="RAW_DOCS_OCR",
                activity_category="research",
                confidence=0.88,
                duration_seconds=research_s,
            )
        )
        offset += 20
    if unprod_s > 0:
        obs.append(
            ActivityObservation(
                observed_at=base + timedelta(minutes=offset),
                application="chrome.exe",
                process_name="chrome.exe",
                window_title="VIDEO",
                ocr_text="RAW_VIDEO_OCR",
                activity_category="entertainment",
                confidence=0.9,
                duration_seconds=unprod_s,
            )
        )
    analytics = compute_daily_analytics(day, obs)
    summary = build_daily_summary(day, obs, base + timedelta(hours=10), analytics=analytics)
    if with_recommendations:
        payload = dict(
            summary.payload,
            ai_summary_status="generated",
            improvement_suggestions=["Batch research blocks in the afternoon."],
            priorities_for_tomorrow=["Protect a 90-minute morning coding block."],
        )
        summary = type(summary)(
            summary_date=summary.summary_date,
            generated_at=summary.generated_at,
            total_active_usage_seconds=summary.total_active_usage_seconds,
            total_idle_seconds=summary.total_idle_seconds,
            category_durations_seconds=summary.category_durations_seconds,
            observation_count=summary.observation_count,
            payload=payload,
        )
    return summary, analytics


def _healthy_hw() -> HardwareSnapshot:
    return HardwareSnapshot(
        total_ram_bytes=16 * 1024**3,
        available_ram_bytes=8 * 1024**3,
        gpu_available=False,
        gpu_name="",
    )


class SemanticMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "activity.sqlite3"
        self.store = ActivityStore(self.db_path)
        self.store.initialize()
        self.creds = _InMemoryCredentialStore()
        self.ollama = _MockEmbeddingProvider("ollama", local=True, dim=8)
        self.prefs = LocalAISettings(
            semantic_memory_enabled=True,
            provider_id="ollama",
            embedding_provider_id="ollama",
            embedding_model_name="all-minilm",
            local_only_mode=True,
            cloud_consent_granted=False,
        )
        self.manager = AIProviderManager(
            policy=self.prefs.to_provider_policy(),
            credential_store=self.creds,
            hardware_probe=_healthy_hw,
            providers=[self.ollama],
        )
        self.service = SemanticMemoryService(
            self.store,
            get_preferences=lambda: self.prefs,
            provider_manager=self.manager,
        )

    def tearDown(self) -> None:
        self.service.shutdown()
        self._tmp.cleanup()

    # ── Schema Migration v2 -> v3 ──

    def test_v2_to_v3_migration_preserves_existing_data(self) -> None:
        legacy_path = Path(self._tmp.name) / "legacy_v2.sqlite3"
        conn = sqlite3.connect(legacy_path)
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
                status TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error_type TEXT,
                retry_after_utc TEXT,
                updated_at_utc TEXT NOT NULL
            );
            INSERT INTO daily_summaries VALUES (
                '2026-12-10', '2026-12-10T20:00:00+00:00', '2027-01-19T20:00:00+00:00',
                3600.0, 0.0, '{"coding": 3600.0}', 5, '{"summary_date":"2026-12-10"}'
            );
            PRAGMA user_version = 2;
            """
        )
        conn.commit()
        conn.close()

        upgraded = ActivityStore(legacy_path)
        upgraded.initialize()
        self.assertIsNotNone(upgraded.get_summary(date(2026, 12, 10)))
        self.assertIn("embedding_blob", upgraded.table_columns("memory_embeddings"))
        self.assertIn("content_hash", upgraded.table_columns("memory_embeddings"))
        check = sqlite3.connect(legacy_path)
        try:
            self.assertEqual(check.execute("PRAGMA user_version").fetchone()[0], 3)
        finally:
            check.close()

    # ── Memory Generation ──

    def test_valid_summary_generates_derived_memories_without_raw_ocr(self) -> None:
        summary, analytics = _make_summary(date(2026, 12, 18), with_recommendations=True)
        candidates, skipped = build_memories_from_daily_summary(
            summary,
            analytics,
            goals=["Protect morning deep work"],
        )
        self.assertEqual(skipped, 0)
        types = {c.memory_type for c in candidates}
        self.assertIn("daily_summary", types)
        self.assertIn("work_session", types)
        self.assertIn("focus_pattern", types)
        self.assertIn("distraction_pattern", types)
        self.assertIn("recommendation_outcome", types)
        self.assertIn("goal_context", types)
        for cand in candidates:
            self.assertNotIn("RAW_OCR_NEVER_EMBEDDED", cand.abstract)
            self.assertNotIn("SECRET_WINDOW_TITLE", cand.abstract)

    def test_empty_summary_generates_no_fabricated_memories(self) -> None:
        empty = build_daily_summary(date(2026, 12, 19), [], datetime.now(UTC))
        candidates, skipped = build_memories_from_daily_summary(empty)
        self.assertEqual(candidates, [])
        self.assertEqual(skipped, 0)

    def test_sensitive_content_is_excluded(self) -> None:
        self.assertTrue(is_sensitive_text("My password for vault is 1234"))
        self.assertTrue(is_sensitive_text("OTP verification code 987654"))
        self.assertTrue(is_sensitive_text("sk-1234567890abcdefghijklmno"))
        self.assertTrue(is_sensitive_text("Used bitwarden.exe earlier"))
        self.assertTrue(is_sensitive_text("Contact user@example.com"))
        summary, analytics = _make_summary(date(2026, 12, 18))
        candidates, skipped = build_memories_from_daily_summary(
            summary,
            analytics,
            goals=[
                "Rotate api key sk-1234567890abcdefghijklmno",
                "Check keepassxc vault password",
                "Complete weekly sprint review",
            ],
        )
        self.assertEqual(skipped, 2)
        goal_abstracts = [c.abstract for c in candidates if c.memory_type == "goal_context"]
        self.assertEqual(len(goal_abstracts), 1)
        self.assertIn("sprint review", goal_abstracts[0])

    def test_duplicate_summaries_are_deduplicated(self) -> None:
        summary, analytics = _make_summary(date(2026, 12, 18))
        first = self.service.ingest_daily_summary(summary, analytics=analytics)
        second = self.service.ingest_daily_summary(summary, analytics=analytics)
        self.assertGreater(first.stored, 0)
        self.assertEqual(first.embedded, first.stored)
        self.assertEqual(second.stored, 0)
        self.assertGreater(second.skipped_duplicate, 0)

    def test_embedding_failure_falls_back_gracefully(self) -> None:
        self.ollama._fail_with = ProviderUnavailableError("Ollama offline", provider_id="ollama")
        summary, analytics = _make_summary(date(2026, 12, 18))
        report = self.service.ingest_daily_summary(summary, analytics=analytics)
        self.assertGreater(report.stored, 0)
        self.assertEqual(report.embedded, 0)
        self.assertEqual(report.fallback_without_embedding, report.stored)
        self.assertIn("offline", report.error.lower())

    def test_provider_unavailable_still_stores_text_abstracts(self) -> None:
        service = SemanticMemoryService(
            self.store,
            get_preferences=lambda: self.prefs,
            provider_manager=None,
        )
        summary, analytics = _make_summary(date(2026, 12, 18))
        report = service.ingest_daily_summary(summary, analytics=analytics)
        self.assertGreater(report.stored, 0)
        self.assertEqual(report.embedded, 0)

    # ── Storage, CRUD, Dimension Validation & Rollback ──

    def test_repository_crud_dimension_check_and_transaction_rollback(self) -> None:
        repo = MemoryRepository(self.store)
        now = datetime.now(UTC)
        vec4 = (1.0, 0.0, 0.0, 0.0)
        blob, dim = pack_embedding(vec4)
        self.assertEqual(dim, 4)
        self.assertIsNotNone(unpack_embedding(blob, 4))
        self.assertIsNone(unpack_embedding(blob, 8))

        rec1 = MemoryRecord(
            memory_id="m1",
            memory_type="daily_summary",
            memory_date=date(2026, 12, 10),
            content_hash=compute_content_hash("daily_summary", date(2026, 12, 10), "Day one"),
            abstract="Day one",
            keywords=("day", "one"),
            metadata={"source": "test"},
            embedding=vec4,
            embedding_dimension=4,
            embedding_model="all-minilm",
            provider_id="ollama",
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(days=40),
        )
        saved, created = repo.save_memory(rec1)
        self.assertTrue(created)
        self.assertEqual(saved.memory_id, "m1")

        # Update
        updated = repo.update_abstract_and_embedding(
            "m1",
            abstract="Day one updated",
            keywords=("day", "updated"),
            embedding=(0.0, 1.0, 0.0, 0.0),
            embedding_model="all-minilm",
            provider_id="ollama",
            updated_at=now + timedelta(minutes=1),
        )
        self.assertTrue(updated)
        fetched = repo.get_by_id("m1")
        assert fetched is not None
        self.assertEqual(fetched.abstract, "Day one updated")

        # Dimension mismatch rejected cleanly
        bad_dim_rec = MemoryRecord(
            memory_id="m2",
            memory_type="focus_pattern",
            memory_date=date(2026, 12, 11),
            content_hash=compute_content_hash("focus_pattern", date(2026, 12, 11), "Day two"),
            abstract="Day two",
            keywords=("day", "two"),
            metadata={},
            embedding=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            embedding_dimension=6,
            embedding_model="all-minilm",
            provider_id="ollama",
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(days=40),
        )
        with self.assertRaises(DimensionMismatchError):
            repo.save_memory(bad_dim_rec)

        # Atomic batch rollback: valid first row must NOT remain when second row mismatches
        good_rec = MemoryRecord(
            memory_id="m_good",
            memory_type="work_session",
            memory_date=date(2026, 12, 12),
            content_hash=compute_content_hash("work_session", date(2026, 12, 12), "Good batch"),
            abstract="Good batch",
            keywords=("good",),
            metadata={},
            embedding=vec4,
            embedding_dimension=4,
            embedding_model="all-minilm",
            provider_id="ollama",
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(days=40),
        )
        with self.assertRaises(DimensionMismatchError):
            repo.save_batch([good_rec, bad_dim_rec])
        self.assertIsNone(repo.get_by_id("m_good"))

        # Delete by ID
        self.assertTrue(repo.delete_by_id("m1"))
        self.assertIsNone(repo.get_by_id("m1"))

    # ── Retrieval ──

    def test_retrieval_ranks_relevant_recent_and_suppresses_duplicates(self) -> None:
        now = datetime.now(UTC)
        old_coding, old_a = _make_summary(date(2026, 11, 25), coding_s=3600.0, unprod_s=0.0)
        new_coding, new_a = _make_summary(date(2026, 12, 19), coding_s=3600.0, unprod_s=0.0)
        self.service.ingest_daily_summary(old_coding, analytics=old_a, now=now)
        self.service.ingest_daily_summary(new_coding, analytics=new_a, now=now)

        # Irrelevant cooking memory
        self.service.repository.save_memory(
            MemoryRecord(
                memory_id="irrelevant",
                memory_type="goal_context",
                memory_date=date(2026, 12, 19),
                content_hash=compute_content_hash(
                    "goal_context", date(2026, 12, 19), "Bake sourdough bread recipe garden"
                ),
                abstract="Bake sourdough bread recipe garden",
                keywords=("bake", "sourdough", "recipe", "garden"),
                metadata={},
                embedding=_deterministic_vec("cooking recipe garden"),
                embedding_dimension=8,
                embedding_model="all-minilm",
                provider_id="ollama",
                created_at=now,
                updated_at=now,
                expires_at=now + timedelta(days=40),
            )
        )

        hits = self.service.retrieve(
            "sustained coding software development focus",
            reference_date=date(2026, 12, 20),
            query_categories=("coding",),
            limit=4,
        )
        self.assertGreater(len(hits), 0)
        self.assertEqual(hits[0].retrieval_mode, "hybrid_vector")
        # Recent coding memory outranks older coding memory
        self.assertEqual(hits[0].record.memory_date, date(2026, 12, 19))
        # Irrelevant cooking memory must not appear
        self.assertTrue(all("sourdough" not in h.record.abstract for h in hits))
        self.assertIn("vector=", hits[0].origin_summary)

    def test_retrieval_keyword_fallback_when_embeddings_missing(self) -> None:
        self.ollama._fail_with = ProviderUnavailableError("offline", provider_id="ollama")
        summary, analytics = _make_summary(date(2026, 12, 18), coding_s=3600.0, unprod_s=1200.0)
        self.service.ingest_daily_summary(summary, analytics=analytics)

        hits = self.service.retrieve(
            "distraction unproductive pattern",
            reference_date=date(2026, 12, 20),
            limit=3,
        )
        self.assertGreater(len(hits), 0)
        self.assertEqual(hits[0].retrieval_mode, "keyword_fallback")
        self.assertIn("keyword fallback", hits[0].origin_summary)

    # ── Privacy & Multi-Provider ──

    def test_cloud_embeddings_blocked_in_local_only_and_without_consent(self) -> None:
        cloud = _MockEmbeddingProvider("openai", local=False, requires_api_key=True, dim=8)
        self.creds.set("openai", "test-key")
        self.manager.register(cloud)

        # local_only_mode=True blocks cloud
        self.prefs = LocalAISettings(
            semantic_memory_enabled=True,
            provider_id="ollama",
            embedding_provider_id="openai",
            embedding_model_name="text-embedding-3-small",
            local_only_mode=True,
            cloud_consent_granted=True,
        )
        self.manager.update_policy(self.prefs.to_provider_policy())
        outcome = self.service.embedding_client.embed_texts(["coding session"], self.prefs)
        self.assertFalse(outcome.available)
        self.assertIn("local-only", outcome.error.lower())
        self.assertEqual(cloud.embed_calls, [])

        # local_only_mode=False without consent still blocks cloud
        self.prefs = LocalAISettings(
            semantic_memory_enabled=True,
            provider_id="ollama",
            embedding_provider_id="openai",
            embedding_model_name="text-embedding-3-small",
            local_only_mode=False,
            cloud_consent_granted=False,
        )
        self.manager.update_policy(self.prefs.to_provider_policy())
        outcome = self.service.embedding_client.embed_texts(["coding session"], self.prefs)
        self.assertFalse(outcome.available)
        self.assertIn("consent", outcome.error.lower())
        self.assertEqual(cloud.embed_calls, [])

        # Explicit opt-in permits cloud embedding
        self.prefs = LocalAISettings(
            semantic_memory_enabled=True,
            provider_id="ollama",
            embedding_provider_id="openai",
            embedding_model_name="text-embedding-3-small",
            local_only_mode=False,
            cloud_consent_granted=True,
        )
        self.manager.update_policy(self.prefs.to_provider_policy())
        outcome = self.service.embedding_client.embed_texts(["coding session"], self.prefs)
        self.assertTrue(outcome.available)
        self.assertEqual(len(cloud.embed_calls), 1)

    def test_disabled_memory_blocks_generation_and_retrieval(self) -> None:
        self.prefs = LocalAISettings(semantic_memory_enabled=False)
        summary, analytics = _make_summary(date(2026, 12, 18))
        report = self.service.ingest_daily_summary(summary, analytics=analytics)
        self.assertEqual(report.stored, 0)
        self.assertFalse(self.service.submit_daily_summary(summary, analytics=analytics))
        self.assertEqual(self.service.retrieve("coding"), [])
        self.assertEqual(self.ollama.embed_calls, [])

    def test_gemini_adapter_embeddings_work_via_provider_manager(self) -> None:
        gemini = _MockEmbeddingProvider(
            "gemini", local=False, requires_api_key=True, model_inventory=False, dim=8
        )
        self.creds.set("gemini", "fake-gem-key")
        self.manager.register(gemini)
        self.prefs = LocalAISettings(
            semantic_memory_enabled=True,
            provider_id="gemini",
            embedding_provider_id="gemini",
            embedding_model_name="text-embedding-004",
            local_only_mode=False,
            cloud_consent_granted=True,
        )
        self.manager.update_policy(self.prefs.to_provider_policy())
        outcome = self.service.embedding_client.embed_texts(["focus coding"], self.prefs)
        self.assertTrue(outcome.available)
        self.assertEqual(outcome.provider_id, "gemini")
        self.assertEqual(outcome.dimensions, 8)

    # ── Retention & Deletion Cascade ──

    def test_retention_source_delete_and_full_delete_leave_no_orphans(self) -> None:
        now = datetime.now(UTC)
        d1 = date(2026, 12, 10)
        d2 = date(2026, 12, 18)
        s1, a1 = _make_summary(d1)
        s2, a2 = _make_summary(d2)
        self.store.commit_daily_summary(s1)
        self.store.commit_daily_summary(s2)
        self.service.ingest_daily_summary(s1, analytics=a1, now=now - timedelta(days=45))
        self.service.ingest_daily_summary(s2, analytics=a2, now=now)

        # Expired memory cleanup via RetentionManager
        mgr = RetentionManager(self.store)
        report = mgr.run(now)
        self.assertGreater(report.memories_deleted, 0)
        self.assertEqual(self.service.repository.list_memories(since_date=d1, until_date=d1), [])

        # Source day deletion cascades cleanly to linked memories
        d2_counts = self.store.delete_day(d2)
        self.assertEqual(set(d2_counts), {"observations", "summaries", "jobs"})
        self.assertEqual(self.service.repository.list_memories(since_date=d2, until_date=d2), [])

        # Orphan cleanup removes summary-derived memory without source summary/obs
        s3, a3 = _make_summary(date(2026, 12, 19))
        self.service.ingest_daily_summary(s3, analytics=a3, now=now)
        _exp, orphans = self.service.run_retention(now)
        self.assertGreater(orphans, 0)

        # Full deletion clears memories too
        s4, a4 = _make_summary(date(2026, 12, 17))
        self.store.commit_daily_summary(s4)
        self.service.ingest_daily_summary(s4, analytics=a4, now=now)
        deleted = self.store.delete_all_data()
        self.assertGreater(deleted["memories"], 0)
        self.assertEqual(self.service.repository.count_memories(), (0, 0))

    # ── Context-Aware Summary & Async Worker ──

    def test_summary_prompt_includes_memory_context_only_when_supplied(self) -> None:
        summary, analytics = _make_summary(date(2026, 12, 18))
        self.service.ingest_daily_summary(summary, analytics=analytics)
        hits = self.service.retrieve("coding focus", reference_date=date(2026, 12, 20), limit=2)
        self.assertGreater(len(hits), 0)

        _sys_plain, user_plain = SummaryPrompt.build(
            date(2026, 12, 20), 3600.0, 0.0, {"coding": 3600.0}
        )
        self.assertNotIn("historical_memory_context", user_plain)

        sys_mem, user_mem = SummaryPrompt.build(
            date(2026, 12, 20),
            3600.0,
            0.0,
            {"coding": 3600.0},
            memory_context=hits,
        )
        self.assertIn("historical_memory_context", user_mem)
        self.assertIn("never fabricate history", sys_mem)
        self.assertNotIn("RAW_OCR_NEVER_EMBEDDED", user_mem)

    def test_async_submission_and_summary_builder_integration(self) -> None:
        s1, a1 = _make_summary(date(2026, 12, 18))
        self.service.ingest_daily_summary(s1, analytics=a1)
        self.prefs = LocalAISettings(
            local_ai_enabled=True,
            activity_insights_enabled=True,
            model_name="qwen3:8b",
            semantic_memory_enabled=True,
            provider_id="ollama",
            embedding_provider_id="ollama",
            embedding_model_name="all-minilm",
        )
        self.manager.update_policy(
            ProviderPolicy(
                local_only_mode=True,
                primary_provider_id="ollama",
                primary_model="qwen3:8b",
            )
        )
        obs = [
            ActivityObservation(
                observed_at=datetime(2026, 12, 19, 10, 0, tzinfo=UTC),
                application="Code.exe",
                process_name="Code.exe",
                window_title="SECRET",
                ocr_text="OCR_SECRET",
                activity_category="coding",
                confidence=0.95,
                duration_seconds=3600.0,
            )
        ]
        gen = build_summary_with_optional_ai(
            self.manager,
            lambda: self.prefs,
            memory_service=self.service,
        )
        result = gen(date(2026, 12, 19), obs, datetime(2026, 12, 19, 20, 0, tzinfo=UTC))
        self.assertEqual(result.payload["ai_summary_status"], "generated")

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if self.service.repository.list_memories(
                since_date=date(2026, 12, 19), until_date=date(2026, 12, 19)
            ):
                break
            time.sleep(0.05)
        stored_new = self.service.repository.list_memories(
            since_date=date(2026, 12, 19), until_date=date(2026, 12, 19)
        )
        self.assertGreater(len(stored_new), 0)


if __name__ == "__main__":
    unittest.main()
