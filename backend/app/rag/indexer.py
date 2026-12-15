"""Knowledge Base indexer using pinned BGE-M3 embeddings (FR-M5-01..03, FR-M5-07)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ai_engine.embeddings.bge_m3 import PINNED_EMBEDDING_MODEL
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.gateway.router import LLMGateway
from app.models.entities import KBChunk


class KnowledgeBaseIndexer:
    """Chunks & indexes contracts, transcripts, and insights into kb_chunks."""

    def __init__(self, gateway: LLMGateway) -> None:
        self.gateway = gateway

    @staticmethod
    def chunk_text(text: str, *, max_chars: int = 900, overlap: int = 120) -> list[str]:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return []
        if len(cleaned) <= max_chars:
            return [cleaned]
        chunks: list[str] = []
        start = 0
        while start < len(cleaned):
            end = min(len(cleaned), start + max_chars)
            chunks.append(cleaned[start:end])
            if end >= len(cleaned):
                break
            start = max(0, end - overlap)
        return chunks

    async def index_source(
        self,
        session: AsyncSession,
        *,
        project_id: str,
        source_type: str,
        source_id: str,
        text: str,
        content_id: str | None = None,
        document_type: str | None = None,
        metadata_json: dict[str, Any] | None = None,
        confidential: bool = False,
    ) -> list[KBChunk]:
        """Embed text chunks with pinned BGE-M3 and replace prior chunks for this source."""
        existing = (
            (
                await session.execute(
                    select(KBChunk).where(
                        KBChunk.project_id == project_id,
                        KBChunk.source_type == source_type,
                        KBChunk.source_id == source_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in existing:
            await session.delete(row)

        chunks = self.chunk_text(text)
        if not chunks:
            return []

        emb_res = await self.gateway.embed(texts=chunks, confidential=confidential)
        vectors: list[list[float]] = list(emb_res.data.get("vectors", []))
        emb_model = str(emb_res.data.get("embedding_model", PINNED_EMBEDDING_MODEL))
        emb_host = str(emb_res.data.get("embedding_host", emb_res.host))

        # FR-M5-07: Mixed-model indexes are prohibited
        if emb_model != PINNED_EMBEDDING_MODEL:
            raise ValueError(
                f"Mixed embedding model rejected: expected '{PINNED_EMBEDDING_MODEL}', "
                f"got '{emb_model}'"
            )

        now = datetime.now(UTC)
        created: list[KBChunk] = []
        for idx, (chunk_str, vec) in enumerate(zip(chunks, vectors, strict=False)):
            row = KBChunk(
                project_id=project_id,
                source_type=source_type,
                source_id=source_id,
                content_id=content_id,
                document_type=document_type,
                chunk_index=idx,
                text=chunk_str,
                metadata_json=metadata_json or {},
                embedding=vec,
                embedding_model=emb_model,
                embedding_host=emb_host,
                embedded_at=now,
            )
            session.add(row)
            created.append(row)
        await session.flush()
        return created
