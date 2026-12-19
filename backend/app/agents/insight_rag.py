"""Insight & Recommendation Agent (Module 5) with evidence grounding & citation validation."""

from __future__ import annotations

import uuid
from typing import Any, TypedDict

from ai_engine.prompts.templates import RAG_QA_SYSTEM_PROMPT, wrap_untrusted_content
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError

from app.agents.checkpointer import get_graph_checkpointer
from app.core.config import Settings
from app.core.gateway.models import AllProvidersExhaustedError, ConfidentialRoutingError
from app.core.gateway.router import LLMGateway
from app.rag.retriever import RetrievedChunk
from app.schemas.contracts import AuditFields, RecommendationRecord


class _RAGAnswerLLM(BaseModel):
    answer: str = Field(min_length=1)
    cited_evidence_ids: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class RAGWorkflowState(TypedDict, total=False):
    project_id: str
    query: str
    retrieved_chunks: list[dict[str, Any]]
    confidential: bool
    answer: str
    cited_sources: list[dict[str, Any]]
    recommendations: list[dict[str, Any]]
    insufficient_evidence: bool
    provider: str
    model: str
    host: str
    degraded: bool
    fallback_events: list[dict[str, Any]]


class RAGAnswerGenerationError(RuntimeError):
    """Raised when a grounded response cannot be generated or validated."""


class InsightRecommendationAgent:
    """Generates cited RAG answers & recommendations from retrieved evidence (FR-M5-05..06)."""

    MIN_RELEVANCE_SCORE = 0.08

    def __init__(self, gateway: LLMGateway, settings: Settings) -> None:
        self.gateway = gateway
        self.settings = settings

    async def run(
        self,
        *,
        task_id: str,
        project_id: str,
        query: str,
        chunks: list[RetrievedChunk],
        confidential: bool = False,
    ) -> RAGWorkflowState:
        builder = StateGraph(RAGWorkflowState)
        builder.add_node("assess_evidence", self._node_assess_evidence)
        builder.add_node("generate_grounded_answer", self._node_generate_answer)
        builder.add_edge(START, "assess_evidence")
        builder.add_edge("assess_evidence", "generate_grounded_answer")
        builder.add_edge("generate_grounded_answer", END)

        initial: RAGWorkflowState = {
            "project_id": project_id,
            "query": query,
            "confidential": confidential,
            "retrieved_chunks": [
                {
                    "chunk_id": c.chunk_id,
                    "project_id": project_id,
                    "source_type": c.source_type,
                    "source_id": c.source_id,
                    "content_id": c.content_id,
                    "document_type": c.document_type,
                    "text": c.text,
                    "score": c.score,
                    "embedding_model": c.embedding_model,
                    "embedding_host": c.embedding_host,
                    "metadata_json": c.metadata_json,
                    "confidential": c.confidential,
                }
                for c in chunks
            ],
            "fallback_events": [],
        }

        async with get_graph_checkpointer(self.settings) as checkpointer:
            compiled = builder.compile(checkpointer=checkpointer)
            raw_result = await compiled.ainvoke(
                initial,
                config={"configurable": {"thread_id": f"rag-{task_id}"}},
            )
            return dict(raw_result)  # type: ignore[return-value]

    async def _node_assess_evidence(self, state: RAGWorkflowState) -> dict[str, Any]:
        chunks = state.get("retrieved_chunks", [])
        relevant = [c for c in chunks if float(c.get("score", 0.0)) >= self.MIN_RELEVANCE_SCORE]
        if not relevant:
            return {
                "insufficient_evidence": True,
                "retrieved_chunks": [],
            }
        return {
            "insufficient_evidence": False,
            "retrieved_chunks": relevant,
        }

    async def _node_generate_answer(self, state: RAGWorkflowState) -> dict[str, Any]:
        if state.get("insufficient_evidence"):
            audit = AuditFields(
                provider="local",
                model="rag-grounding-guard",
                host="localhost",
                degraded=False,
                confidence_note="No matching evidence in knowledge base.",
            )
            msg = (
                "Insufficient evidence in the project knowledge base to answer this question "
                "or generate a grounded recommendation. Please upload and analyze relevant "
                "media, contracts, or audience datasets first."
            )
            rec = RecommendationRecord(
                recommendation_id=f"rec-{uuid.uuid4().hex[:8]}",
                text=msg,
                supporting_evidence_ids=[],
                retrieval_scores=[],
                insufficient_evidence=True,
                audit=audit,
            )
            return {
                "answer": msg,
                "cited_sources": [],
                "recommendations": [rec.model_dump(mode="json")],
                "provider": "local",
                "model": "rag-grounding-guard",
                "host": "localhost",
                "degraded": False,
            }

        chunks = state.get("retrieved_chunks", [])
        by_chunk_id = {str(c["chunk_id"]): c for c in chunks}
        evidence_block = "\n\n".join(
            f"[evidence_id={c['chunk_id']} | source_type={c['source_type']} | "
            f"source_id={c['source_id']} | score={c['score']} | "
            f"source_metadata={c.get('metadata_json', {})}]\n{c['text']}"
            for c in chunks
        )
        wrapped = wrap_untrusted_content(evidence_block, source_label="kb_evidence")
        prompt = (
            f"User Question: {state['query']}\n\n"
            "Return JSON with keys: 'answer' (grounded answer citing evidence_ids), "
            "'cited_evidence_ids' (list of exact evidence_id strings from the retrieved chunks), "
            "and 'recommendations' (list of 1-3 concise actionable decision-support strings).\n\n"
            f"{wrapped}"
        )

        provider = "local"
        model = "rag-extractive-fallback"
        host = "localhost"
        degraded = False
        fallbacks: list[dict[str, Any]] = []
        answer = ""
        cited_ids: list[str] = []
        rec_texts: list[str] = []

        try:
            res = await self.gateway.generate_json(
                system_prompt=RAG_QA_SYSTEM_PROMPT,
                user_prompt=prompt,
                schema_model=_RAGAnswerLLM,
                confidential=state.get("confidential", False),
            )
            parsed: _RAGAnswerLLM = res.data
            answer = parsed.answer.strip()
            if not answer:
                raise ValueError("The provider returned an empty answer.")
            provider = res.provider
            model = res.model
            host = res.host
            degraded = res.degraded
            fallbacks = [f.model_dump(mode="json") for f in res.fallback_events]
            cited_ids = [cid for cid in parsed.cited_evidence_ids if cid in by_chunk_id]
            rec_texts = parsed.recommendations
        except (
            AllProvidersExhaustedError,
            ConfidentialRoutingError,
            ValidationError,
            ValueError,
        ) as exc:
            raise RAGAnswerGenerationError(
                "The configured providers could not generate a valid grounded answer."
            ) from exc

        if not cited_ids:
            answer = (
                "The retrieved records did not include valid supporting citations, so I cannot "
                "provide a grounded answer. Re-index relevant project evidence and try again."
            )
            rec = RecommendationRecord(
                recommendation_id=f"rec-{uuid.uuid4().hex[:8]}",
                text=answer,
                supporting_evidence_ids=[],
                retrieval_scores=[],
                insufficient_evidence=True,
                audit=AuditFields(
                    provider="local",
                    model="rag-grounding-guard",
                    host="localhost",
                    degraded=False,
                    confidence_note="The model did not cite any retrieved evidence.",
                ),
            )
            return {
                "answer": answer,
                "cited_sources": [],
                "recommendations": [rec.model_dump(mode="json")],
                "insufficient_evidence": True,
                "provider": "local",
                "model": "rag-grounding-guard",
                "host": "localhost",
                "degraded": False,
                "fallback_events": [],
            }

        cited_sources = [by_chunk_id[cid] for cid in cited_ids if cid in by_chunk_id]
        scores = [float(by_chunk_id[cid]["score"]) for cid in cited_ids if cid in by_chunk_id]
        audit = AuditFields(
            provider=provider,
            model=model,
            host=host,
            degraded=degraded,
            confidence_note=(
                "Grounded against validated KB chunks using the configured provider."
            ),
        )
        recs = [
            RecommendationRecord(
                recommendation_id=f"rec-{uuid.uuid4().hex[:8]}",
                text=txt,
                supporting_evidence_ids=cited_ids,
                retrieval_scores=scores,
                insufficient_evidence=False,
                audit=audit,
            ).model_dump(mode="json")
            for txt in (rec_texts or [answer])
        ]

        return {
            "answer": answer,
            "cited_sources": cited_sources,
            "recommendations": recs,
            "provider": provider,
            "model": model,
            "host": host,
            "degraded": degraded,
            "fallback_events": fallbacks,
        }
