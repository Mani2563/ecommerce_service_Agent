import asyncio
import random
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    SerializerProtocol,
    get_checkpoint_id,
    get_checkpoint_metadata,
)

try:
    from langgraph.checkpoint.base import writes_sort_key
except ImportError:
    def writes_sort_key(task_path: str, task_id: str, idx: int) -> tuple[str, str, int]:
        """Fallback sort key compatible with langgraph-checkpoint >= 4.0."""
        return (task_path or "", task_id, int(idx))

from app.database.connection import get_connection

CHECKPOINTS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS langgraph_checkpoints (
    thread_id VARCHAR(128) NOT NULL,
    checkpoint_ns VARCHAR(191) NOT NULL DEFAULT '',
    checkpoint_id VARCHAR(128) NOT NULL,
    parent_checkpoint_id VARCHAR(128) NULL,
    checkpoint_type VARCHAR(64) NOT NULL,
    checkpoint_blob LONGBLOB NOT NULL,
    metadata_type VARCHAR(64) NOT NULL,
    metadata_blob LONGBLOB NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id),
    INDEX idx_lg_checkpoints_parent (thread_id, checkpoint_ns, parent_checkpoint_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

CHECKPOINT_BLOBS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS langgraph_checkpoint_blobs (
    thread_id VARCHAR(128) NOT NULL,
    checkpoint_ns VARCHAR(191) NOT NULL DEFAULT '',
    channel VARCHAR(128) NOT NULL,
    version VARCHAR(128) NOT NULL,
    value_type VARCHAR(64) NOT NULL,
    value_blob LONGBLOB NULL,
    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

CHECKPOINT_WRITES_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS langgraph_checkpoint_writes (
    thread_id VARCHAR(128) NOT NULL,
    checkpoint_ns VARCHAR(191) NOT NULL DEFAULT '',
    checkpoint_id VARCHAR(128) NOT NULL,
    task_id VARCHAR(128) NOT NULL,
    idx INT NOT NULL,
    channel VARCHAR(128) NOT NULL,
    value_type VARCHAR(64) NOT NULL,
    value_blob LONGBLOB NOT NULL,
    task_path VARCHAR(255) NOT NULL DEFAULT '',
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

_checkpoint_tables_lock = threading.Lock()
_checkpoint_tables_initialized = False


def ensure_checkpoint_tables() -> None:
    """Create LangGraph checkpoint tables in MySQL if missing."""
    global _checkpoint_tables_initialized
    if _checkpoint_tables_initialized:
        return

    with _checkpoint_tables_lock:
        if _checkpoint_tables_initialized:
            return
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(CHECKPOINTS_TABLE_DDL)
                cursor.execute(CHECKPOINT_BLOBS_TABLE_DDL)
                cursor.execute(CHECKPOINT_WRITES_TABLE_DDL)
            conn.commit()
            _checkpoint_tables_initialized = True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


class MySQLCheckpointSaver(BaseCheckpointSaver[str]):
    """Persistent LangGraph checkpointer backed by the application's MySQL database."""

    def __init__(self, *, serde: SerializerProtocol | None = None) -> None:
        super().__init__(serde=serde)
        ensure_checkpoint_tables()

    def get_next_version(self, current: str | None, channel: None) -> str:
        """Generate monotonically sortable version strings matching InMemorySaver."""
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(current.split(".")[0])
        next_v = current_v + 1
        next_h = random.random()
        return f"{next_v:032}.{next_h:016}"

    def _load_blobs(
        self,
        cursor,
        thread_id: str,
        checkpoint_ns: str,
        versions: ChannelVersions,
    ) -> dict[str, Any]:
        if not versions:
            return {}

        pairs = [(str(channel), str(ver)) for channel, ver in versions.items()]
        placeholders = ", ".join(["(%s, %s)"] * len(pairs))
        params: list[Any] = [thread_id, checkpoint_ns]
        for channel, ver in pairs:
            params.extend((channel, ver))

        cursor.execute(
            f"""
            SELECT channel, value_type, value_blob
            FROM langgraph_checkpoint_blobs
            WHERE thread_id = %s
              AND checkpoint_ns = %s
              AND (channel, version) IN ({placeholders})
            """,
            tuple(params),
        )
        result: dict[str, Any] = {}
        for row in cursor.fetchall():
            if row["value_type"] == "empty":
                continue
            blob = row["value_blob"] if row["value_blob"] is not None else b""
            result[row["channel"]] = self.serde.loads_typed(
                (row["value_type"], bytes(blob))
            )
        return result

    def _load_writes(
        self,
        cursor,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
    ) -> list[tuple[str, str, Any]]:
        cursor.execute(
            """
            SELECT task_id, idx, channel, value_type, value_blob, task_path
            FROM langgraph_checkpoint_writes
            WHERE thread_id = %s
              AND checkpoint_ns = %s
              AND checkpoint_id = %s
            """,
            (thread_id, checkpoint_ns, checkpoint_id),
        )
        rows = list(cursor.fetchall())
        rows.sort(
            key=lambda r: writes_sort_key(
                r["task_path"] or "", r["task_id"], int(r["idx"])
            )
        )
        return [
            (
                row["task_id"],
                row["channel"],
                self.serde.loads_typed(
                    (row["value_type"], bytes(row["value_blob"]))
                ),
            )
            for row in rows
        ]

    def _build_checkpoint_tuple(
        self,
        cursor,
        row: dict[str, Any],
        tuple_config: RunnableConfig,
        metadata: CheckpointMetadata | None = None,
    ) -> CheckpointTuple:
        thread_id = row["thread_id"]
        checkpoint_ns = row["checkpoint_ns"]
        checkpoint_id = row["checkpoint_id"]
        parent_checkpoint_id = row["parent_checkpoint_id"]

        checkpoint_obj: Checkpoint = self.serde.loads_typed(
            (row["checkpoint_type"], bytes(row["checkpoint_blob"]))
        )
        loaded_metadata = (
            metadata
            if metadata is not None
            else self.serde.loads_typed(
                (row["metadata_type"], bytes(row["metadata_blob"]))
            )
        )
        channel_values = self._load_blobs(
            cursor,
            thread_id,
            checkpoint_ns,
            checkpoint_obj.get("channel_versions", {}),
        )
        pending_writes = self._load_writes(
            cursor, thread_id, checkpoint_ns, checkpoint_id
        )
        parent_config: RunnableConfig | None = (
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": parent_checkpoint_id,
                }
            }
            if parent_checkpoint_id
            else None
        )
        return CheckpointTuple(
            config=tuple_config,
            checkpoint={**checkpoint_obj, "channel_values": channel_values},
            metadata=loaded_metadata,
            parent_config=parent_config,
            pending_writes=pending_writes,
        )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        """Fetch a checkpoint tuple from MySQL for the given thread configuration."""
        ensure_checkpoint_tables()
        configurable = config.get("configurable", {})
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        requested_cp_id = get_checkpoint_id(config)

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                if requested_cp_id:
                    cursor.execute(
                        """
                        SELECT thread_id, checkpoint_ns, checkpoint_id,
                               parent_checkpoint_id, checkpoint_type, checkpoint_blob,
                               metadata_type, metadata_blob
                        FROM langgraph_checkpoints
                        WHERE thread_id = %s
                          AND checkpoint_ns = %s
                          AND checkpoint_id = %s
                        LIMIT 1
                        """,
                        (thread_id, checkpoint_ns, requested_cp_id),
                    )
                else:
                    cursor.execute(
                        """
                        SELECT thread_id, checkpoint_ns, checkpoint_id,
                               parent_checkpoint_id, checkpoint_type, checkpoint_blob,
                               metadata_type, metadata_blob
                        FROM langgraph_checkpoints
                        WHERE thread_id = %s
                          AND checkpoint_ns = %s
                        ORDER BY checkpoint_id DESC
                        LIMIT 1
                        """,
                        (thread_id, checkpoint_ns),
                    )
                row = cursor.fetchone()
                if row is None:
                    return None

                tuple_config: RunnableConfig = (
                    config
                    if requested_cp_id
                    else {
                        "configurable": {
                            "thread_id": thread_id,
                            "checkpoint_ns": checkpoint_ns,
                            "checkpoint_id": row["checkpoint_id"],
                        }
                    }
                )
                return self._build_checkpoint_tuple(cursor, row, tuple_config)
        finally:
            conn.close()

    def _list_sync(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> list[CheckpointTuple]:
        ensure_checkpoint_tables()
        if limit is not None and limit <= 0:
            return []

        where_clauses: list[str] = []
        params: list[Any] = []
        if config:
            configurable = config.get("configurable", {})
            if "thread_id" in configurable and configurable["thread_id"] is not None:
                where_clauses.append("thread_id = %s")
                params.append(str(configurable["thread_id"]))
            if "checkpoint_ns" in configurable and configurable["checkpoint_ns"] is not None:
                where_clauses.append("checkpoint_ns = %s")
                params.append(str(configurable["checkpoint_ns"]))
            if config_cp_id := get_checkpoint_id(config):
                where_clauses.append("checkpoint_id = %s")
                params.append(config_cp_id)

        if before and (before_cp_id := get_checkpoint_id(before)):
            where_clauses.append("checkpoint_id < %s")
            params.append(before_cp_id)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""
                    SELECT thread_id, checkpoint_ns, checkpoint_id,
                           parent_checkpoint_id, checkpoint_type, checkpoint_blob,
                           metadata_type, metadata_blob
                    FROM langgraph_checkpoints
                    {where_sql}
                    ORDER BY checkpoint_id DESC
                    """,
                    tuple(params),
                )
                rows = list(cursor.fetchall())
                results: list[CheckpointTuple] = []
                for row in rows:
                    metadata = self.serde.loads_typed(
                        (row["metadata_type"], bytes(row["metadata_blob"]))
                    )
                    if filter and not all(
                        query_value == metadata.get(query_key)
                        for query_key, query_value in filter.items()
                    ):
                        continue

                    tuple_config: RunnableConfig = {
                        "configurable": {
                            "thread_id": row["thread_id"],
                            "checkpoint_ns": row["checkpoint_ns"],
                            "checkpoint_id": row["checkpoint_id"],
                        }
                    }
                    results.append(
                        self._build_checkpoint_tuple(
                            cursor, row, tuple_config, metadata=metadata
                        )
                    )
                    if limit is not None and len(results) >= limit:
                        break
                return results
        finally:
            conn.close()

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        """List matching checkpoint tuples in descending checkpoint order."""
        yield from self._list_sync(config, filter=filter, before=before, limit=limit)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """Persist a checkpoint, its metadata, and its versioned channel blobs to MySQL."""
        ensure_checkpoint_tables()
        configurable = config.get("configurable", {})
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        parent_checkpoint_id = configurable.get("checkpoint_id")

        checkpoint_copy = checkpoint.copy()
        values: dict[str, Any] = checkpoint_copy.pop("channel_values", {})

        cp_type, cp_blob = self.serde.dumps_typed(checkpoint_copy)
        meta_type, meta_blob = self.serde.dumps_typed(
            get_checkpoint_metadata(config, metadata)
        )

        blob_rows: list[tuple[str, str, str, str, str, bytes]] = []
        for channel, version in new_versions.items():
            if channel in values:
                val_type, val_blob = self.serde.dumps_typed(values[channel])
            else:
                val_type, val_blob = ("empty", b"")
            blob_rows.append(
                (thread_id, checkpoint_ns, str(channel), str(version), val_type, val_blob)
            )

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                if blob_rows:
                    cursor.executemany(
                        """
                        INSERT INTO langgraph_checkpoint_blobs (
                            thread_id, checkpoint_ns, channel, version, value_type, value_blob
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            value_type = VALUES(value_type),
                            value_blob = VALUES(value_blob)
                        """,
                        blob_rows,
                    )
                cursor.execute(
                    """
                    INSERT INTO langgraph_checkpoints (
                        thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
                        checkpoint_type, checkpoint_blob, metadata_type, metadata_blob
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        parent_checkpoint_id = VALUES(parent_checkpoint_id),
                        checkpoint_type = VALUES(checkpoint_type),
                        checkpoint_blob = VALUES(checkpoint_blob),
                        metadata_type = VALUES(metadata_type),
                        metadata_blob = VALUES(metadata_blob)
                    """,
                    (
                        thread_id,
                        checkpoint_ns,
                        checkpoint["id"],
                        parent_checkpoint_id,
                        cp_type,
                        cp_blob,
                        meta_type,
                        meta_blob,
                    ),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        """Persist intermediate or special (e.g. interrupt/resume) writes to MySQL."""
        if not writes:
            return

        ensure_checkpoint_tables()
        configurable = config.get("configurable", {})
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        checkpoint_id = str(configurable["checkpoint_id"])

        insert_only_rows: list[tuple[str, str, str, str, int, str, str, bytes, str]] = []
        upsert_rows: list[tuple[str, str, str, str, int, str, str, bytes, str]] = []
        for idx, (channel, value) in enumerate(writes):
            mapped_idx = WRITES_IDX_MAP.get(channel, idx)
            val_type, val_blob = self.serde.dumps_typed(value)
            row = (
                thread_id,
                checkpoint_ns,
                checkpoint_id,
                task_id,
                mapped_idx,
                str(channel),
                val_type,
                val_blob,
                task_path,
            )
            if mapped_idx >= 0:
                insert_only_rows.append(row)
            else:
                upsert_rows.append(row)

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                if insert_only_rows:
                    cursor.executemany(
                        """
                        INSERT IGNORE INTO langgraph_checkpoint_writes (
                            thread_id, checkpoint_ns, checkpoint_id, task_id, idx,
                            channel, value_type, value_blob, task_path
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        insert_only_rows,
                    )
                if upsert_rows:
                    cursor.executemany(
                        """
                        INSERT INTO langgraph_checkpoint_writes (
                            thread_id, checkpoint_ns, checkpoint_id, task_id, idx,
                            channel, value_type, value_blob, task_path
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            channel = VALUES(channel),
                            value_type = VALUES(value_type),
                            value_blob = VALUES(value_blob),
                            task_path = VALUES(task_path)
                        """,
                        upsert_rows,
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def delete_thread(self, thread_id: str) -> None:
        """Delete all checkpoints, blobs, and pending writes for a thread ID."""
        ensure_checkpoint_tables()
        clean_tid = str(thread_id)
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM langgraph_checkpoint_writes WHERE thread_id = %s",
                    (clean_tid,),
                )
                cursor.execute(
                    "DELETE FROM langgraph_checkpoint_blobs WHERE thread_id = %s",
                    (clean_tid,),
                )
                cursor.execute(
                    "DELETE FROM langgraph_checkpoints WHERE thread_id = %s",
                    (clean_tid,),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        """Asynchronously fetch a checkpoint tuple without blocking the event loop."""
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        """Asynchronously yield matching checkpoint tuples from MySQL."""
        items = await asyncio.to_thread(
            self._list_sync, config, filter=filter, before=before, limit=limit
        )
        for item in items:
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """Asynchronously persist a checkpoint without blocking the event loop."""
        return await asyncio.to_thread(
            self.put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        """Asynchronously persist intermediate writes without blocking the event loop."""
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        """Asynchronously delete all checkpoints and writes for a thread ID."""
        await asyncio.to_thread(self.delete_thread, thread_id)


def get_checkpointer() -> MySQLCheckpointSaver:
    """Create the persistent MySQL-backed LangGraph checkpointer instance."""
    return MySQLCheckpointSaver()
