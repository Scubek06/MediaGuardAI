"""Module 5 routes: Knowledge Base indexing, hybrid retrieval, and grounded RAG chat."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.insight_rag import InsightRecommendationAgent
from app.api.dependencies import get_app_settings, get_llm_gateway
from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableAppError, ValidationAppError
from app.core.gateway.router import LLMGateway
from app.core.security import get_current_user, record_audit_log, verify_project_access
from app.db.session import get_db_session
from app.models.entities import AIAgentLog, AITask, Contract, KBChunk, Recommendation, User
from app.rag.indexer import KBIndexingError, KnowledgeBaseIndexer
from app.rag.retriever import HybridRetriever
from app.schemas.audience_rag_reports import KBIndexRequest, RagChatRequest, RagChatResponse

router = APIRouter(tags=["Module 5: Knowledge Base & RAG"])


def _serialize_cited_source(project_id: str, source: dict[str, Any]) -> dict[str, Any]:
    metadata = source.get("metadata_json")
    metadata = metadata if isinstance(metadata, dict) else {}
    return {
        **source,
        "project_id": project_id,
        "source_reference": {
            "project_id": project_id,
            "chunk_id": source.get("chunk_id"),
            "source_type": source.get("source_type"),
            "source_id": source.get("source_id"),
            "content_id": source.get("content_id"),
            "clause_id": metadata.get("clause_id"),
        },
    }


@router.post(
    "/kb/index",
    status_code=status.HTTP_201_CREATED,
    summary="Chunk and embed text into project pgvector KB using pinned BGE-M3",
)
async def index_kb_source(
    payload: KBIndexRequest,
    current_user: User = Depends(get_current_user),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    await verify_project_access(payload.project_id, current_user, session)
    if payload.source_type == "contract_clause":
        raise ValidationAppError(
            "Contract clauses are indexed only from human-reviewed contract records."
        )
    try:
        chunks = await KnowledgeBaseIndexer(gateway).index_source(
            session,
            project_id=payload.project_id,
            source_type=payload.source_type,
            source_id=payload.source_id,
            content_id=payload.content_id,
            document_type=payload.document_type,
            text=payload.text,
            confidential=payload.confidential,
        )
    except KBIndexingError as exc:
        raise ServiceUnavailableAppError(str(exc)) from exc
    await session.commit()
    return {
        "indexed_chunks": len(chunks),
        "embedding_model": chunks[0].embedding_model if chunks else None,
        "embedding_host": chunks[0].embedding_host if chunks else None,
    }


@router.get(
    "/kb/chunks",
    summary="Inspect indexed knowledge base chunks and embedding metadata (FR-M5-02)",
)
async def list_kb_chunks(
    project_id: str = Query(...),
    source_type: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    project = await verify_project_access(project_id, current_user, session)
    allow_confidential = current_user.role == "admin" or project.owner_id == current_user.id
    stmt = select(KBChunk).where(KBChunk.project_id == project_id)
    if not allow_confidential:
        stmt = stmt.where(KBChunk.confidential.is_(False))
    stmt = stmt.where(
        or_(
            KBChunk.source_type != "contract_clause",
            exists(
                select(Contract.id).where(
                    Contract.id == KBChunk.source_id,
                    Contract.project_id == KBChunk.project_id,
                    Contract.kb_sync_status == "synced",
                )
            ),
        )
    )
    if source_type:
        stmt = stmt.where(KBChunk.source_type == source_type)
    rows = (
        (await session.execute(stmt.order_by(KBChunk.created_at.desc()).limit(100))).scalars().all()
    )
    return [
        {
            "id": r.id,
            "source_type": r.source_type,
            "source_id": r.source_id,
            "content_id": r.content_id,
            "document_type": r.document_type,
            "confidential": r.confidential,
            "metadata_json": r.metadata_json,
            "source_title": r.metadata_json.get("contract_title"),
            "source_filename": r.metadata_json.get("contract_filename"),
            "clause_id": r.metadata_json.get("clause_id"),
            "page_number": r.metadata_json.get("page_number"),
            "text_span": r.metadata_json.get("text_span"),
            "review_status": r.metadata_json.get("review_status"),
            "chunk_index": r.chunk_index,
            "text": r.text,
            "embedding_model": r.embedding_model,
            "embedding_host": r.embedding_host,
            "embedded_at": r.embedded_at.isoformat(),
        }
        for r in rows
    ]


@router.get(
    "/recommendations",
    summary="List evidence-grounded recommendations for a project",
)
async def list_recommendations(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    await verify_project_access(project_id, current_user, session)
    rows = (
        (
            await session.execute(
                select(Recommendation)
                .where(Recommendation.project_id == project_id)
                .order_by(Recommendation.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "recommendation_id": r.id,
            "text": r.text,
            "supporting_evidence_ids": r.supporting_evidence_ids,
            "retrieval_scores": r.retrieval_scores,
            "insufficient_evidence": r.insufficient_evidence,
            "provider": r.provider,
            "model": r.model,
            "degraded": r.degraded,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post(
    "/ai/chat",
    response_model=RagChatResponse,
    summary="Answer user question via hybrid RAG with verified DB source citations (FR-M6-09)",
)
async def ai_rag_chat(
    payload: RagChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> RagChatResponse:
    project = await verify_project_access(payload.project_id, current_user, session)
    allow_confidential = current_user.role == "admin" or project.owner_id == current_user.id

    task = AITask(
        project_id=payload.project_id,
        task_type="rag_chat",
        status="running",
        progress=20,
        status_message="Retrieving evidence from pgvector KB",
        input_payload={"query": payload.query},
        started_at=datetime.now(UTC),
    )
    session.add(task)
    await session.flush()

    retriever = HybridRetriever(gateway)
    chunks, retrieval_audit = await retriever.retrieve(
        session,
        project_id=payload.project_id,
        query=payload.query,
        top_k=payload.top_k,
        source_type=payload.source_type,
        content_id=payload.content_id,
        document_type=payload.document_type,
        confidential=payload.confidential,
        allow_confidential=allow_confidential,
    )

    contains_confidential_evidence = any(chunk.confidential for chunk in chunks)
    generation_confidential = payload.confidential or contains_confidential_evidence
    agent = InsightRecommendationAgent(gateway=gateway, settings=settings)
    state = await agent.run(
        task_id=task.id,
        project_id=payload.project_id,
        query=payload.query,
        chunks=chunks,
        confidential=generation_confidential,
    )

    recs = list(state.get("recommendations", []))
    for r in recs:
        session.add(
            Recommendation(
                project_id=payload.project_id,
                text=str(r["text"]),
                supporting_evidence_ids=list(r.get("supporting_evidence_ids", [])),
                retrieval_scores=list(r.get("retrieval_scores", [])),
                insufficient_evidence=bool(r.get("insufficient_evidence", False)),
                provider=str(state.get("provider", "local")),
                model=str(state.get("model", "rag")),
                host=str(state.get("host", "localhost")),
                degraded=bool(state.get("degraded", False)),
            )
        )

    task.status = "completed"
    task.progress = 100
    task.status_message = "RAG answer generated"
    task.completed_at = datetime.now(UTC)
    cited_sources = [
        _serialize_cited_source(payload.project_id, source)
        for source in state.get("cited_sources", [])
    ]
    task.result_payload = {
        "insufficient_evidence": state.get("insufficient_evidence", False),
        "rag_source_ids": [str(source["chunk_id"]) for source in cited_sources],
        "rag_sources": [source["source_reference"] for source in cited_sources],
        "degraded": bool(state.get("degraded", False)),
    }

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="InsightRecommendationAgent",
            action="ai_chat",
            status="completed",
            provider=str(state.get("provider", "local")),
            model=str(state.get("model", "rag")),
            host=str(state.get("host", "localhost")),
            degraded=bool(state.get("degraded", False)),
            input_ref=payload.project_id,
            output_ref=task.id,
            fallback_events=list(state.get("fallback_events", [])),
        )
    )
    await record_audit_log(
        session,
        action="ai.chat",
        resource_type="project",
        resource_id=payload.project_id,
        user_id=current_user.id,
        project_id=payload.project_id,
        details={"cited_count": len(state.get("cited_sources", []))},
        request=request,
    )
    await session.commit()

    return RagChatResponse(
        project_id=payload.project_id,
        query=payload.query,
        answer=str(state.get("answer", "")),
        insufficient_evidence=bool(state.get("insufficient_evidence", False)),
        cited_sources=cited_sources,
        recommendations=recs,
        retrieval_audit=retrieval_audit,
        generation_audit={
            "provider": state.get("provider", "local"),
            "model": state.get("model", "rag"),
            "host": state.get("host", "localhost"),
            "degraded": state.get("degraded", False),
            "fallback_events": state.get("fallback_events", []),
            "confidential_evidence_used": contains_confidential_evidence,
        },
    )
