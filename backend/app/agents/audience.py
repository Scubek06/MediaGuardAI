"""Audience Intelligence Agent (Module 4) using LangGraph + hybrid local NLP + LLM summary."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, TypedDict

from ai_engine.document_processing.audience_nlp import (
    NormalizedComment,
    normalize_and_preprocess_comments,
)
from ai_engine.prompts.templates import AUDIENCE_SUMMARY_SYSTEM_PROMPT, wrap_untrusted_content
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agents.checkpointer import get_graph_checkpointer
from app.core.config import Settings
from app.core.gateway.router import LLMGateway


class _AudienceSummaryLLM(BaseModel):
    topics: list[str] = Field(default_factory=list)
    aspects: list[dict[str, Any]] = Field(default_factory=list)
    complaints: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    summary: str = ""
    sample_comment_ids: list[str] = Field(default_factory=list)


class AudienceWorkflowState(TypedDict, total=False):
    content_id: str
    source: str
    period: str
    raw_comments: list[dict[str, Any]]
    normalized_comments: list[dict[str, Any]]
    dataset_size: int
    sentiment_distribution: dict[str, float]
    language_mix: dict[str, float]
    trend: list[dict[str, Any]]
    topics: list[str]
    aspects: list[dict[str, Any]]
    complaints: list[str]
    suggestions: list[str]
    sample_comment_ids: list[str]
    summary: str
    limitations: str
    provider: str
    model: str
    host: str
    degraded: bool
    fallback_events: list[dict[str, Any]]


_STOPWORDS = {
    "the",
    "and",
    "is",
    "this",
    "that",
    "for",
    "with",
    "was",
    "are",
    "very",
    "have",
    "from",
    "but",
    "not",
    "you",
    "your",
    "it",
    "in",
    "on",
    "to",
    "of",
    "a",
    "an",
}


class AudienceIntelligenceAgent:
    """Runs hybrid local comment sentiment + batched LLM topic/aspect summarization."""

    def __init__(self, gateway: LLMGateway, settings: Settings) -> None:
        self.gateway = gateway
        self.settings = settings

    async def run(
        self,
        *,
        task_id: str,
        content_id: str,
        source: str,
        period: str,
        raw_comments: list[dict[str, Any]],
        batch_size: int = 40,
    ) -> AudienceWorkflowState:
        builder = StateGraph(AudienceWorkflowState)
        builder.add_node("preprocess_and_score", self._node_preprocess_and_score)
        builder.add_node("summarize_insights", self._node_summarize)
        builder.add_edge(START, "preprocess_and_score")
        builder.add_edge("preprocess_and_score", "summarize_insights")
        builder.add_edge("summarize_insights", END)

        initial: AudienceWorkflowState = {
            "content_id": content_id,
            "source": source,
            "period": period,
            "raw_comments": raw_comments,
            "fallback_events": [],
        }

        async with get_graph_checkpointer(self.settings) as checkpointer:
            compiled = builder.compile(checkpointer=checkpointer)
            raw_result = await compiled.ainvoke(
                initial,
                config={"configurable": {"thread_id": f"audience-{task_id}"}},
            )
            return dict(raw_result)  # type: ignore[return-value]

    async def _node_preprocess_and_score(self, state: AudienceWorkflowState) -> dict[str, Any]:
        normalized: list[NormalizedComment] = normalize_and_preprocess_comments(
            state.get("raw_comments", []),
            content_id=state["content_id"],
            source=state["source"],
        )
        valid = [c for c in normalized if not c.is_spam and not c.is_duplicate]
        total_valid = len(valid)

        sent_counts = Counter(c.sentiment for c in valid)
        lang_counts = Counter(c.language for c in valid)
        sentiment_dist = (
            {
                k: round((sent_counts.get(k, 0) / total_valid) * 100.0, 2)
                for k in ("positive", "neutral", "negative")
            }
            if total_valid > 0
            else {"positive": 0.0, "neutral": 0.0, "negative": 0.0}
        )
        language_mix = (
            {lang: round((cnt / total_valid) * 100.0, 2) for lang, cnt in lang_counts.items()}
            if total_valid > 0
            else {}
        )

        # Daily trend aggregation derived strictly from collected timestamps (FR-M4-10)
        by_day: dict[str, Counter[str]] = defaultdict(Counter)
        for c in valid:
            day_key = c.timestamp.date().isoformat()
            by_day[day_key][c.sentiment] += 1
        trend = [
            {
                "date": day,
                "positive": counts.get("positive", 0),
                "neutral": counts.get("neutral", 0),
                "negative": counts.get("negative", 0),
            }
            for day, counts in sorted(by_day.items())
        ]

        return {
            "normalized_comments": [
                {
                    "external_comment_id": c.external_comment_id,
                    "text": c.text,
                    "timestamp": c.timestamp.isoformat(),
                    "likes": c.likes,
                    "language": c.language,
                    "sentiment": c.sentiment,
                    "sentiment_score": c.sentiment_score,
                    "is_spam": c.is_spam,
                    "is_duplicate": c.is_duplicate,
                    "source": c.source,
                    "content_id": c.content_id,
                    "author_hash": c.author_hash,
                }
                for c in normalized
            ],
            "dataset_size": total_valid,
            "sentiment_distribution": sentiment_dist,
            "language_mix": language_mix,
            "trend": trend,
        }

    async def _node_summarize(self, state: AudienceWorkflowState) -> dict[str, Any]:
        valid_comments = [
            c
            for c in state.get("normalized_comments", [])
            if not c.get("is_spam") and not c.get("is_duplicate")
        ]
        if not valid_comments:
            return {
                "topics": [],
                "aspects": [],
                "complaints": [],
                "suggestions": [],
                "sample_comment_ids": [],
                "summary": "No non-spam comments were available for analysis.",
                "limitations": "Empty dataset after spam and duplicate filtering.",
                "provider": "local",
                "model": "xlm-r-local",
                "host": "localhost",
                "degraded": True,
            }

        # Batch sample up to 40 representative comments per FR-M4-06
        sample_batch = sorted(valid_comments, key=lambda c: int(c.get("likes", 0)), reverse=True)[
            :40
        ]
        sample_ids = [str(c["external_comment_id"]) for c in sample_batch[:8]]
        formatted_comments = "\n".join(
            f"[{c['external_comment_id']} | {c['language']} | {c['sentiment']}] {c['text'][:220]}"
            for c in sample_batch
        )

        wrapped = wrap_untrusted_content(formatted_comments, source_label="audience_comments")
        prompt = (
            f"Sentiment distribution (%): {state.get('sentiment_distribution')}\n"
            f"Language mix (%): {state.get('language_mix')}\n"
            f"Dataset size (valid comments): {state.get('dataset_size')}\n"
            "Return JSON with keys: 'topics' (list[str]), "
            "'aspects' (list[{aspect, sentiment, mention_count}]), "
            "'complaints' (list[str]), 'suggestions' (list[str]), 'summary' (str), "
            "'sample_comment_ids' (list[str] chosen strictly from the provided IDs).\n\n"
            f"{wrapped}"
        )

        try:
            res = await self.gateway.generate_json(
                system_prompt=AUDIENCE_SUMMARY_SYSTEM_PROMPT,
                user_prompt=prompt,
                schema_model=_AudienceSummaryLLM,
                confidential=False,
            )
            parsed: _AudienceSummaryLLM = res.data
            valid_id_set = {str(c["external_comment_id"]) for c in valid_comments}
            grounded_ids = [cid for cid in parsed.sample_comment_ids if cid in valid_id_set]
            return {
                "topics": parsed.topics,
                "aspects": parsed.aspects,
                "complaints": parsed.complaints,
                "suggestions": parsed.suggestions,
                "sample_comment_ids": grounded_ids or sample_ids,
                "summary": parsed.summary,
                "limitations": (
                    "Multilingual sentiment models may misread sarcasm or regional idioms. "
                    "Percentages reflect collected valid comments only."
                ),
                "provider": res.provider,
                "model": res.model,
                "host": res.host,
                "degraded": res.degraded,
                "fallback_events": [f.model_dump(mode="json") for f in res.fallback_events],
            }
        except Exception:
            # FR-M4-07: If LLMs fail, compute sentiment locally & label degraded
            words: Counter[str] = Counter()
            complaints: list[str] = []
            suggestions: list[str] = []
            for c in valid_comments:
                txt = str(c["text"])
                for tok in re.findall(r"[A-Za-z]{4,}", txt.lower()):
                    if tok not in _STOPWORDS:
                        words[tok] += 1
                if c["sentiment"] == "negative" and len(complaints) < 5:
                    complaints.append(txt[:140])
                if (
                    any(k in txt.lower() for k in ("please", "should", "add", "need", "suggest"))
                    and len(suggestions) < 5
                ):
                    suggestions.append(txt[:140])

            topics = [w for w, _ in words.most_common(6)]
            dist = state.get("sentiment_distribution", {})
            return {
                "topics": topics,
                "aspects": [
                    {"aspect": t, "sentiment": "mixed", "mention_count": cnt}
                    for t, cnt in words.most_common(4)
                ],
                "complaints": complaints,
                "suggestions": suggestions,
                "sample_comment_ids": sample_ids,
                "summary": (
                    f"Local degraded analysis of {len(valid_comments)} comments: "
                    f"{dist.get('positive', 0)}% positive, {dist.get('neutral', 0)}% neutral, "
                    f"{dist.get('negative', 0)}% negative. "
                    "LLM narrative summary deferred until provider recovery."
                ),
                "limitations": (
                    "Degraded mode: comment-level sentiment computed locally; "
                    "LLM summarization deferred. "
                    "Sentiment models may misread sarcasm or regional idioms."
                ),
                "provider": "local",
                "model": "xlm-r-lexicon-local",
                "host": "localhost",
                "degraded": True,
            }
