"""SQLite repository for compact semantic memory records inside ``activity.sqlite3``."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import cast

from paws_ai.intelligence.memory.embeddings import pack_embedding, unpack_embedding
from paws_ai.intelligence.memory.models import (
    VALID_MEMORY_TYPES,
    DimensionMismatchError,
    MemoryRecord,
    MemoryType,
)
from paws_ai.storage.database import ActivityStore


def _utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Memory timestamps must be timezone-aware.")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _validate_record_shape(record: MemoryRecord) -> tuple[bytes | None, int]:
    if record.memory_type not in VALID_MEMORY_TYPES:
        raise ValueError(f"Unsupported memory_type: {record.memory_type}")
    if not record.memory_id.strip():
        raise ValueError("memory_id cannot be empty.")
    if not record.content_hash.strip():
        raise ValueError("content_hash cannot be empty.")
    if not record.abstract.strip():
        raise ValueError("abstract cannot be empty.")
    if record.embedding is None:
        if record.embedding_dimension != 0:
            raise DimensionMismatchError(
                "embedding_dimension must be 0 when embedding vector is None."
            )
        return None, 0
    blob, dim = pack_embedding(record.embedding)
    if record.embedding_dimension not in (0, dim):
        raise DimensionMismatchError(
            f"Vector length {dim} does not match embedding_dimension "
            f"{record.embedding_dimension}."
        )
    return blob, dim


def _row_to_record(row: sqlite3.Row) -> MemoryRecord:
    raw_dim = int(row["embedding_dimension"])
    raw_blob = row["embedding_blob"]
    arr = unpack_embedding(bytes(raw_blob) if raw_blob is not None else None, raw_dim)
    embedding: tuple[float, ...] | None = (
        tuple(float(v) for v in arr.tolist()) if arr is not None else None
    )
    raw_keywords = json.loads(row["keywords_json"]) if row["keywords_json"] else []
    keywords = tuple(str(item) for item in raw_keywords) if isinstance(raw_keywords, list) else ()
    raw_meta = json.loads(row["metadata_json"]) if row["metadata_json"] else {}
    metadata: dict[str, object] = raw_meta if isinstance(raw_meta, dict) else {}
    raw_type = str(row["memory_type"])
    memory_type = cast(MemoryType, raw_type if raw_type in VALID_MEMORY_TYPES else "daily_summary")
    return MemoryRecord(
        memory_id=str(row["memory_id"]),
        memory_type=memory_type,
        memory_date=date.fromisoformat(str(row["memory_date"])),
        content_hash=str(row["content_hash"]),
        abstract=str(row["abstract"]),
        keywords=keywords,
        metadata=metadata,
        embedding=embedding,
        embedding_dimension=raw_dim if embedding is not None else 0,
        embedding_model=str(row["embedding_model"]),
        provider_id=str(row["provider_id"]),
        created_at=datetime.fromisoformat(str(row["created_at_utc"])),
        updated_at=datetime.fromisoformat(str(row["updated_at_utc"])),
        expires_at=datetime.fromisoformat(str(row["expires_at_utc"])),
    )


class MemoryRepository:
    """Transactional CRUD and metadata queries over the ``memory_embeddings`` table."""

    def __init__(self, store: ActivityStore) -> None:
        self._store = store

    def save_memory(self, record: MemoryRecord) -> tuple[MemoryRecord, bool]:
        """Insert a new memory record or return the existing row on hash collision."""
        blob, dim = _validate_record_shape(record)
        with self._store._connect() as connection:
            existing = connection.execute(
                "SELECT * FROM memory_embeddings WHERE content_hash = ?",
                (record.content_hash,),
            ).fetchone()
            if existing is not None:
                return _row_to_record(existing), False
            if dim > 0:
                self._check_dimension_compatibility(
                    connection,
                    provider_id=record.provider_id,
                    embedding_model=record.embedding_model,
                    dimension=dim,
                )
            connection.execute(
                """
                INSERT INTO memory_embeddings (
                    memory_id, memory_type, memory_date, content_hash, abstract,
                    keywords_json, metadata_json, embedding_blob, embedding_dimension,
                    embedding_model, provider_id, created_at_utc, updated_at_utc, expires_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.memory_id,
                    record.memory_type,
                    record.memory_date.isoformat(),
                    record.content_hash,
                    record.abstract,
                    json.dumps(list(record.keywords), ensure_ascii=True),
                    json.dumps(record.metadata, ensure_ascii=True),
                    blob,
                    dim,
                    record.embedding_model,
                    record.provider_id,
                    _utc_text(record.created_at),
                    _utc_text(record.updated_at),
                    _utc_text(record.expires_at),
                ),
            )
            saved_row = connection.execute(
                "SELECT * FROM memory_embeddings WHERE memory_id = ?",
                (record.memory_id,),
            ).fetchone()
        assert saved_row is not None
        return _row_to_record(saved_row), True

    def save_batch(self, records: Sequence[MemoryRecord]) -> tuple[int, int]:
        """Atomically persist a batch of records; rolls back completely on any error."""
        if not records:
            return 0, 0
        prepared = [(record, *_validate_record_shape(record)) for record in records]
        inserted = 0
        skipped = 0
        with self._store._connect() as connection:
            for record, blob, dim in prepared:
                existing = connection.execute(
                    "SELECT 1 FROM memory_embeddings WHERE content_hash = ?",
                    (record.content_hash,),
                ).fetchone()
                if existing is not None:
                    skipped += 1
                    continue
                if dim > 0:
                    self._check_dimension_compatibility(
                        connection,
                        provider_id=record.provider_id,
                        embedding_model=record.embedding_model,
                        dimension=dim,
                    )
                connection.execute(
                    """
                    INSERT INTO memory_embeddings (
                        memory_id, memory_type, memory_date, content_hash, abstract,
                        keywords_json, metadata_json, embedding_blob, embedding_dimension,
                        embedding_model, provider_id, created_at_utc, updated_at_utc,
                        expires_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.memory_id,
                        record.memory_type,
                        record.memory_date.isoformat(),
                        record.content_hash,
                        record.abstract,
                        json.dumps(list(record.keywords), ensure_ascii=True),
                        json.dumps(record.metadata, ensure_ascii=True),
                        blob,
                        dim,
                        record.embedding_model,
                        record.provider_id,
                        _utc_text(record.created_at),
                        _utc_text(record.updated_at),
                        _utc_text(record.expires_at),
                    ),
                )
                inserted += 1
        return inserted, skipped

    def get_by_id(self, memory_id: str) -> MemoryRecord | None:
        with self._store._connect(write=False) as connection:
            row = connection.execute(
                "SELECT * FROM memory_embeddings WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()
        return _row_to_record(row) if row is not None else None

    def get_by_hash(self, content_hash: str) -> MemoryRecord | None:
        with self._store._connect(write=False) as connection:
            row = connection.execute(
                "SELECT * FROM memory_embeddings WHERE content_hash = ?",
                (content_hash,),
            ).fetchone()
        return _row_to_record(row) if row is not None else None

    def existing_hashes(self, hashes: Sequence[str]) -> set[str]:
        if not hashes:
            return set()
        placeholders = ",".join("?" for _ in hashes)
        with self._store._connect(write=False) as connection:
            rows = connection.execute(
                f"SELECT content_hash FROM memory_embeddings "
                f"WHERE content_hash IN ({placeholders})",
                list(hashes),
            ).fetchall()
        return {str(row["content_hash"]) for row in rows}

    def list_memories(
        self,
        *,
        memory_types: Sequence[str] | None = None,
        since_date: date | None = None,
        until_date: date | None = None,
        limit: int = 200,
    ) -> list[MemoryRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if memory_types:
            filtered = [mt for mt in memory_types if mt in VALID_MEMORY_TYPES]
            if not filtered:
                return []
            placeholders = ",".join("?" for _ in filtered)
            clauses.append(f"memory_type IN ({placeholders})")
            params.extend(filtered)
        if since_date is not None:
            clauses.append("memory_date >= ?")
            params.append(since_date.isoformat())
        if until_date is not None:
            clauses.append("memory_date <= ?")
            params.append(until_date.isoformat())
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, int(limit)))
        with self._store._connect(write=False) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM memory_embeddings
                {where_sql}
                ORDER BY memory_date DESC, updated_at_utc DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [_row_to_record(row) for row in rows]

    def update_abstract_and_embedding(
        self,
        memory_id: str,
        *,
        abstract: str,
        keywords: tuple[str, ...],
        embedding: tuple[float, ...] | None,
        embedding_model: str,
        provider_id: str,
        updated_at: datetime,
    ) -> bool:
        if not abstract.strip():
            raise ValueError("abstract cannot be empty.")
        blob: bytes | None = None
        dim = 0
        if embedding is not None:
            blob, dim = pack_embedding(embedding)
        with self._store._connect() as connection:
            if dim > 0:
                self._check_dimension_compatibility(
                    connection,
                    provider_id=provider_id,
                    embedding_model=embedding_model,
                    dimension=dim,
                    exclude_memory_id=memory_id,
                )
            cursor = connection.execute(
                """
                UPDATE memory_embeddings
                SET abstract = ?, keywords_json = ?, embedding_blob = ?,
                    embedding_dimension = ?, embedding_model = ?, provider_id = ?,
                    updated_at_utc = ?
                WHERE memory_id = ?
                """,
                (
                    abstract,
                    json.dumps(list(keywords), ensure_ascii=True),
                    blob,
                    dim,
                    embedding_model,
                    provider_id,
                    _utc_text(updated_at),
                    memory_id,
                ),
            )
            return cursor.rowcount == 1

    def delete_by_id(self, memory_id: str) -> bool:
        with self._store._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM memory_embeddings WHERE memory_id = ?",
                (memory_id,),
            )
            return cursor.rowcount == 1

    def delete_by_date(self, memory_date: date) -> int:
        with self._store._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM memory_embeddings WHERE memory_date = ?",
                (memory_date.isoformat(),),
            )
            return cursor.rowcount

    def delete_all(self) -> int:
        with self._store._connect() as connection:
            cursor = connection.execute("DELETE FROM memory_embeddings")
            return cursor.rowcount

    def delete_expired(self, now: datetime) -> int:
        return self._store.delete_expired_memories(now)

    def count_memories(self) -> tuple[int, int]:
        with self._store._connect(write=False) as connection:
            row = connection.execute(
                """
                SELECT COUNT(*),
                       SUM(CASE WHEN embedding_blob IS NOT NULL AND embedding_dimension > 0
                                THEN 1 ELSE 0 END)
                FROM memory_embeddings
                """
            ).fetchone()
        total = int(row[0] or 0)
        embedded = int(row[1] or 0)
        return total, embedded

    def estimated_storage_bytes(self) -> int:
        with self._store._connect(write=False) as connection:
            row = connection.execute(
                """
                SELECT COALESCE(SUM(
                    LENGTH(abstract)
                    + COALESCE(LENGTH(embedding_blob), 0)
                    + LENGTH(keywords_json)
                    + LENGTH(metadata_json)
                ), 0)
                FROM memory_embeddings
                """
            ).fetchone()
        return int(row[0] or 0)

    @staticmethod
    def _check_dimension_compatibility(
        connection: sqlite3.Connection,
        *,
        provider_id: str,
        embedding_model: str,
        dimension: int,
        exclude_memory_id: str | None = None,
    ) -> None:
        if exclude_memory_id is not None:
            row = connection.execute(
                """
                SELECT embedding_dimension FROM memory_embeddings
                WHERE provider_id = ? AND embedding_model = ?
                  AND embedding_dimension > 0 AND memory_id != ?
                LIMIT 1
                """,
                (provider_id, embedding_model, exclude_memory_id),
            ).fetchone()
        else:
            row = connection.execute(
                """
                SELECT embedding_dimension FROM memory_embeddings
                WHERE provider_id = ? AND embedding_model = ?
                  AND embedding_dimension > 0
                LIMIT 1
                """,
                (provider_id, embedding_model),
            ).fetchone()
        if row is not None and int(row[0]) != dimension:
            raise DimensionMismatchError(
                f"Dimension mismatch for {provider_id}/{embedding_model}: "
                f"stored {int(row[0])}, received {dimension}."
            )
