from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

import aiosqlite

from orchestrator.models import WorkflowRecord, utc_now


class WorkflowStore(Protocol):
    async def init(self) -> None: ...

    async def close(self) -> None: ...

    async def save(self, record: WorkflowRecord) -> None: ...

    async def get(self, workflow_id: str) -> WorkflowRecord | None: ...

    async def append_event(self, workflow_id: str, event: dict[str, Any]) -> None: ...

    async def list_events(self, workflow_id: str) -> list[dict[str, Any]]: ...


class SqliteWorkflowStore:
    """Local stand-in for Cloud SQL. Persists workflow documents and events."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._db: aiosqlite.Connection | None = None

    async def init(self) -> None:
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS workflows (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        await self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workflow_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    def _conn(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("store is not initialized")
        return self._db

    async def save(self, record: WorkflowRecord) -> None:
        record.updated_at = utc_now()
        payload = record.model_dump(mode="json")
        payload["events"] = []
        await self._conn().execute(
            """
            INSERT INTO workflows (id, payload, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at
            """,
            (record.id, json.dumps(payload), record.updated_at.isoformat()),
        )
        await self._conn().commit()

    async def get(self, workflow_id: str) -> WorkflowRecord | None:
        cursor = await self._conn().execute(
            "SELECT payload FROM workflows WHERE id = ?",
            (workflow_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        record = WorkflowRecord.model_validate(json.loads(row["payload"]))
        record.events = await self.list_events(workflow_id)
        return record

    async def append_event(self, workflow_id: str, event: dict[str, Any]) -> None:
        await self._conn().execute(
            "INSERT INTO events (workflow_id, payload, created_at) VALUES (?, ?, ?)",
            (workflow_id, json.dumps(event), utc_now().isoformat()),
        )
        await self._conn().commit()

    async def list_events(self, workflow_id: str) -> list[dict[str, Any]]:
        cursor = await self._conn().execute(
            "SELECT payload FROM events WHERE workflow_id = ? ORDER BY id ASC",
            (workflow_id,),
        )
        rows = await cursor.fetchall()
        return [json.loads(row["payload"]) for row in rows]


class PostgresWorkflowStore:
    """Cloud SQL (PostgreSQL) store. Used only when STATE_STORE=cloudsql."""

    def __init__(self, database_url: str) -> None:
        if not database_url:
            raise RuntimeError("DATABASE_URL is required when STATE_STORE=cloudsql")
        self.database_url = database_url
        self._pool: Any = None

    async def init(self) -> None:
        try:
            import asyncpg
        except ImportError as exc:  # pragma: no cover - optional production dependency
            raise RuntimeError(
                "asyncpg is required when STATE_STORE=cloudsql. Install the gcp extra: uv sync --extra gcp"
            ) from exc
        self._pool = await asyncpg.create_pool(self.database_url)
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workflows (
                    id TEXT PRIMARY KEY,
                    payload JSONB NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL
                )
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id BIGSERIAL PRIMARY KEY,
                    workflow_id TEXT NOT NULL,
                    payload JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL
                )
                """
            )

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def save(self, record: WorkflowRecord) -> None:
        record.updated_at = utc_now()
        payload = record.model_dump(mode="json")
        payload["events"] = []
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO workflows (id, payload, updated_at)
                VALUES ($1, $2::jsonb, $3)
                ON CONFLICT (id) DO UPDATE SET payload = EXCLUDED.payload, updated_at = EXCLUDED.updated_at
                """,
                record.id,
                json.dumps(payload),
                record.updated_at,
            )

    async def get(self, workflow_id: str) -> WorkflowRecord | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow("SELECT payload FROM workflows WHERE id = $1", workflow_id)
        if row is None:
            return None
        payload = row["payload"]
        if isinstance(payload, str):
            payload = json.loads(payload)
        record = WorkflowRecord.model_validate(payload)
        record.events = await self.list_events(workflow_id)
        return record

    async def append_event(self, workflow_id: str, event: dict[str, Any]) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO events (workflow_id, payload, created_at) VALUES ($1, $2::jsonb, $3)",
                workflow_id,
                json.dumps(event),
                utc_now(),
            )

    async def list_events(self, workflow_id: str) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT payload FROM events WHERE workflow_id = $1 ORDER BY id ASC",
                workflow_id,
            )
        events: list[dict[str, Any]] = []
        for row in rows:
            payload = row["payload"]
            events.append(json.loads(payload) if isinstance(payload, str) else payload)
        return events
