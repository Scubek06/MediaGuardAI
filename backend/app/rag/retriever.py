"""Hybrid SQL + pgvector retriever with PostgreSQL cosine search and SQLite parity (FR-M5-04)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ai_engine.embeddings.bge_m3 import PINNED_EMBEDDING_MODEL, cosine_similarity
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.gateway.router import LLMGateway
from app.models.entities import Contract, KBChunk


@dataclass
class RetrievedChunk:
    """Single retrieved KB chunk with similarity score and source provenance."""

    chunk_id: str
    source_type: str
    source_id: str
    content_id: str | None
    document_type: str | None
    text: str
    score: float
    embedding_model: str
    embedding_host: str
    metadata_json: dict[str, Any]
    confidential: bool


class HybridRetriever:
    """Combines SQL metadata filtering with pgvector cosine similarity search."""

    def __init__(self, gateway: LLMGateway) -> None:
        self.gateway = gateway

    async def retrieve(
        self,
        session: AsyncSession,
        *,
        project_id: str,
        query: str,
        top_k: int = 5,
        source_type: str | None = None,
        content_id: str | None = None,
        document_type: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        confidential: bool = False,
        allow_confidential: bool = False,
    ) -> tuple[list[RetrievedChunk], dict[str, Any]]:
        """Embed query using pinned BGE-M3 and perform filtered vector retrieval."""
        emb_res = await self.gateway.embed(texts=[query], confidential=confidential)
        query_vec: list[float] = list(emb_res.data["vectors"][0])

        stmt = select(KBChunk).where(
            KBChunk.project_id == project_id,
            KBChunk.embedding_model == PINNED_EMBEDDING_MODEL,
            or_(
                KBChunk.source_type != "contract_clause",
                exists(
                    select(Contract.id).where(
                        Contract.id == KBChunk.source_id,
                        Contract.project_id == KBChunk.project_id,
                        Contract.kb_sync_status == "synced",
                    )
                ),
            ),
        )
        if not allow_confidential:
            stmt = stmt.where(KBChunk.confidential.is_(False))
        if source_type:
            stmt = stmt.where(KBChunk.source_type == source_type)
        if content_id:
            stmt = stmt.where(KBChunk.content_id == content_id)
        if document_type:
            stmt = stmt.where(KBChunk.document_type == document_type)
        if date_from:
            stmt = stmt.where(KBChunk.created_at >= date_from)
        if date_to:
            stmt = stmt.where(KBChunk.created_at <= date_to)

        bind = session.get_bind()
        is_pg = bind is not None and bind.dialect.name == "postgresql"

        scored: list[RetrievedChunk] = []
        if is_pg:
            dist_expr = KBChunk.embedding.cosine_distance(query_vec)
            pg_stmt = stmt.add_columns(dist_expr.label("distance")).order_by(dist_expr).limit(top_k)
            rows = (await session.execute(pg_stmt)).all()
            for chunk, distance in rows:
                sim = max(0.0, round(1.0 - float(distance), 4))
                scored.append(
                    RetrievedChunk(
                        chunk_id=chunk.id,
                        source_type=chunk.source_type,
                        source_id=chunk.source_id,
                        content_id=chunk.content_id,
                        document_type=chunk.document_type,
                        text=chunk.text,
                        score=sim,
                        embedding_model=chunk.embedding_model,
                        embedding_host=chunk.embedding_host,
                        metadata_json=chunk.metadata_json,
                        confidential=chunk.confidential,
                    )
                )
        else:
            candidates = (await session.execute(stmt)).scalars().all()
            for chunk in candidates:
                sim = round(cosine_similarity(query_vec, chunk.embedding), 4)
                scored.append(
                    RetrievedChunk(
                        chunk_id=chunk.id,
                        source_type=chunk.source_type,
                        source_id=chunk.source_id,
                        content_id=chunk.content_id,
                        document_type=chunk.document_type,
                        text=chunk.text,
                        score=sim,
                        embedding_model=chunk.embedding_model,
                        embedding_host=chunk.embedding_host,
                        metadata_json=chunk.metadata_json,
                        confidential=chunk.confidential,
                    )
                )
            scored.sort(key=lambda item: item.score, reverse=True)
            scored = scored[:top_k]

        audit = {
            "embedding_model": emb_res.data.get("embedding_model", PINNED_EMBEDDING_MODEL),
            "embedding_host": emb_res.data.get("embedding_host", emb_res.host),
            "degraded": emb_res.degraded,
        }
        return scored, audit
