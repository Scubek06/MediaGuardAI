"""PostgreSQL / SQLite LangGraph checkpoint manager (FR-D-03, NFR-R-03)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import MemorySaver

from app.core.config import Settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def get_graph_checkpointer(settings: Settings) -> AsyncIterator[Any]:
    """Provide a durable LangGraph checkpointer backed by PostgreSQL or local SQLite."""
    db_url = settings.sync_database_url
    if db_url.startswith("postgresql"):
        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

            conn_str = db_url.replace("postgresql+psycopg://", "postgresql://")
            async with AsyncPostgresSaver.from_conn_string(conn_str) as saver:
                await saver.setup()
                yield saver
                return
        except Exception as exc:
            logger.warning("Postgres checkpointer unavailable (%s); falling back to SQLite.", exc)

    try:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        cp_path = Path(settings.storage_root) / "langgraph_checkpoints.sqlite"
        cp_path.parent.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as saver:
            yield saver
            return
    except Exception as exc:
        logger.warning("SQLite checkpointer unavailable (%s); using in-memory saver.", exc)
        yield MemorySaver()
