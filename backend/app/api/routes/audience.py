"""Module 4 routes: YouTube/CSV/JSON audience ingestion & multilingual hybrid sentiment."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from ai_engine.document_processing.audience_nlp import parse_uploaded_comments
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.audience import AudienceIntelligenceAgent
from app.api.dependencies import get_app_settings, get_llm_gateway
from app.core.config import Settings
from app.core.exceptions import NotFoundError, ServiceUnavailableAppError, ValidationAppError
from app.core.gateway.models import AllProvidersExhaustedError
from app.core.gateway.router import LLMGateway
from app.core.security import (
    get_current_user,
    record_audit_log,
    require_roles,
    verify_project_access,
)
from app.db.session import get_db_session
from app.models.entities import (
    AIAgentLog,
    AITask,
    AudienceComment,
    AudienceInsightRecord,
    EngagementMetric,
    PublishedContent,
    User,
)
from app.rag.indexer import KBIndexingError, KnowledgeBaseIndexer
from app.schemas.audience_rag_reports import AudienceInsightResponse

router = APIRouter(tags=["Module 4: Audience Intelligence"])
logger = logging.getLogger(__name__)

_YOUTUBE_ID_RE = re.compile(
    r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})"
)


def _extract_youtube_id(url_or_id: str) -> str:
    cleaned = url_or_id.strip()
    match = _YOUTUBE_ID_RE.search(cleaned)
    if match:
        return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", cleaned):
        return cleaned
    raise ValidationAppError(
        "Invalid YouTube URL or 11-character video ID.",
        details={"input": url_or_id},
    )


async def _serialize_audience(
    session: AsyncSession,
    content: PublishedContent,
    insight: AudienceInsightRecord,
) -> AudienceInsightResponse:
    comments = (
        (
            await session.execute(
                select(AudienceComment)
                .where(AudienceComment.content_id == content.id)
                .order_by(AudienceComment.likes.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    return AudienceInsightResponse(
        content_id=content.id,
        insight_id=insight.id,
        project_id=content.project_id,
        platform=content.platform,
        external_content_id=content.external_content_id,
        title=content.title,
        source=insight.source,
        period=insight.period,
        dataset_size=insight.dataset_size,
        sentiment_distribution=insight.sentiment_distribution,
        topics=insight.topics,
        aspects=insight.aspects,
        trend=insight.trend,
        complaints=insight.complaints,
        suggestions=insight.suggestions,
        sample_comment_ids=insight.sample_comment_ids,
        language_mix=insight.language_mix,
        summary=insight.summary,
        limitations=insight.limitations,
        comments_preview=[
            {
                "id": c.external_comment_id,
                "text": c.text,
                "language": c.language,
                "sentiment": c.sentiment,
                "sentiment_score": c.sentiment_score,
                "likes": c.likes,
                "is_spam": c.is_spam,
                "is_duplicate": c.is_duplicate,
                "source": c.source,
            }
            for c in comments
        ],
        audit={
            "provider": insight.provider,
            "model": insight.model,
            "host": insight.host,
            "degraded": insight.degraded,
            "fallback_events": insight.fallback_events,
        },
        created_at=insight.created_at,
    )


@router.post(
    "/audience/analyze",
    response_model=AudienceInsightResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest YouTube comments or CSV/JSON upload and run multilingual analysis",
)
async def analyze_audience(
    request: Request,
    project_id: str | None = Form(default=None),
    title: str | None = Form(default=None),
    source: str | None = Form(default=None),
    youtube_url_or_id: str | None = Form(default=None),
    asset_id: str | None = Form(default=None),
    period: str = Form(default="recent"),
    max_results: int = Form(default=100),
    file: UploadFile | None = File(default=None),
    current_user: User = Depends(require_roles("audience_analyst", "producer")),
    settings: Settings = Depends(get_app_settings),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> AudienceInsightResponse:
    """Supports both multipart CSV/JSON upload and application/json YouTube/inline requests."""
    comments_inline: list[dict[str, Any]] = []
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        body = await request.json()
        project_id = body.get("project_id")
        title = body.get("title")
        source = body.get("source", "youtube")
        youtube_url_or_id = body.get("youtube_url_or_id")
        asset_id = body.get("asset_id")
        period = body.get("period", "recent")
        max_results = int(body.get("max_results", 100))
        comments_inline = list(body.get("comments", []))

    if not project_id:
        raise ValidationAppError("project_id is required.")
    await verify_project_access(project_id, current_user, session)

    resolved_source = (source or ("csv" if file else "youtube")).lower()
    raw_comments: list[dict[str, Any]] = []
    platform = resolved_source
    ext_id = f"upload-{uuid.uuid4().hex[:8]}"
    source_url = None
    eng_views = 0
    eng_likes = 0

    if file is not None:
        raw_bytes = await file.read()
        if not raw_bytes:
            raise ValidationAppError("Uploaded audience comment file is empty.")
        fname = file.filename or "comments.csv"
        raw_comments = parse_uploaded_comments(
            raw_bytes, filename=fname, content_id=ext_id, source=resolved_source
        )
        platform = "csv" if fname.lower().endswith(".csv") else "json"
        resolved_source = platform
        title = title or fname
    elif comments_inline:
        raw_comments = comments_inline
        platform = resolved_source
        title = title or "Inline Audience Dataset"
    elif youtube_url_or_id:
        video_id = _extract_youtube_id(youtube_url_or_id)
        ext_id = video_id
        platform = "youtube"
        resolved_source = "youtube"
        source_url = f"https://www.youtube.com/watch?v={video_id}"
        try:
            yt_comments = await gateway.fetch_youtube(
                video_id=video_id, action="comments", max_results=max_results
            )
            raw_comments = list(yt_comments.data.get("comments", []))
            try:
                yt_meta = await gateway.fetch_youtube(video_id=video_id, action="metadata")
                snip = yt_meta.data.get("snippet", {})
                stats = yt_meta.data.get("statistics", {})
                title = title or snip.get("title") or f"YouTube {video_id}"
                eng_views = int(stats.get("viewCount", 0))
                eng_likes = int(stats.get("likeCount", 0))
            except Exception:
                title = title or f"YouTube {video_id}"
        except AllProvidersExhaustedError as exc:
            reasons = exc.details.get("reasons", []) if isinstance(exc.details, dict) else []
            detail_msg = "; ".join(str(r) for r in reasons) or exc.message
            raise ServiceUnavailableAppError(
                f"Platform audience data unavailable: {detail_msg}. "
                "Upload a CSV or JSON comment export as an offline fallback.",
                details={"video_id": video_id, "reasons": reasons},
            ) from exc
    else:
        raise ValidationAppError(
            "Provide a CSV/JSON file upload, inline comments, or a YouTube URL/video ID."
        )

    content = PublishedContent(
        project_id=project_id,
        asset_id=asset_id,
        platform=platform,
        external_content_id=ext_id,
        title=title,
        source_url=source_url,
    )
    session.add(content)
    await session.flush()

    session.add(
        EngagementMetric(
            content_id=content.id,
            views=eng_views,
            likes=eng_likes or sum(int(c.get("likes") or 0) for c in raw_comments),
            comments_count=len(raw_comments),
            shares=0,
        )
    )

    task = AITask(
        project_id=project_id,
        task_type="audience_analysis",
        status="running",
        progress=20,
        status_message="Running multilingual sentiment & topic extraction",
        input_payload={"content_id": content.id, "raw_count": len(raw_comments)},
        started_at=datetime.now(UTC),
    )
    session.add(task)
    await session.flush()

    agent = AudienceIntelligenceAgent(gateway=gateway, settings=settings)
    state = await agent.run(
        task_id=task.id,
        content_id=content.id,
        source=resolved_source,
        period=period,
        raw_comments=raw_comments,
    )

    for c in state.get("normalized_comments", []):
        session.add(
            AudienceComment(
                content_id=content.id,
                external_comment_id=str(c["external_comment_id"]),
                author_hash=c.get("author_hash"),
                text=str(c["text"]),
                language=str(c["language"]),
                sentiment=str(c["sentiment"]),
                sentiment_score=float(c["sentiment_score"]),
                likes=int(c["likes"]),
                is_spam=bool(c["is_spam"]),
                is_duplicate=bool(c["is_duplicate"]),
                source=str(c["source"]),
                commented_at=datetime.fromisoformat(str(c["timestamp"])),
            )
        )

    insight = AudienceInsightRecord(
        content_id=content.id,
        source=resolved_source,
        period=period,
        dataset_size=int(state.get("dataset_size", 0)),
        sentiment_distribution=dict(state.get("sentiment_distribution", {})),
        topics=list(state.get("topics", [])),
        aspects=list(state.get("aspects", [])),
        trend=list(state.get("trend", [])),
        complaints=list(state.get("complaints", [])),
        suggestions=list(state.get("suggestions", [])),
        sample_comment_ids=list(state.get("sample_comment_ids", [])),
        language_mix=dict(state.get("language_mix", {})),
        summary=state.get("summary"),
        limitations=state.get("limitations"),
        provider=str(state.get("provider", "local")),
        model=str(state.get("model", "xlm-r-local")),
        host=str(state.get("host", "localhost")),
        degraded=bool(state.get("degraded", False)),
        fallback_events=list(state.get("fallback_events", [])),
    )
    session.add(insight)
    await session.flush()

    # Index insight summary into Module 5 KB (FR-M5-01)
    try:
        kb_text = (
            f"Audience Insight for {title or ext_id} ({platform}): "
            f"Dataset size={insight.dataset_size}. Sentiment={insight.sentiment_distribution}. "
            f"Topics={', '.join(insight.topics)}. Summary: {insight.summary}"
        )
        await KnowledgeBaseIndexer(gateway).index_source(
            session,
            project_id=project_id,
            source_type="audience_insight",
            source_id=insight.id,
            content_id=content.id,
            document_type="audience_insight",
            text=kb_text,
            confidential=False,
        )
    except KBIndexingError as exc:
        logger.error("Knowledge Base indexing failed for audience insight %s: %s", insight.id, exc)

    task.status = "completed"
    task.progress = 100
    task.status_message = f"Analyzed {insight.dataset_size} valid comments"
    task.completed_at = datetime.now(UTC)
    task.result_payload = {
        "content_id": content.id,
        "insight_id": insight.id,
        "degraded": insight.degraded,
    }

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="AudienceIntelligenceAgent",
            action="analyze_audience",
            status="completed",
            provider=insight.provider,
            model=insight.model,
            host=insight.host,
            degraded=insight.degraded,
            input_ref=content.id,
            output_ref=insight.id,
            fallback_events=insight.fallback_events,
        )
    )
    await record_audit_log(
        session,
        action="audience.analyzed",
        resource_type="published_content",
        resource_id=content.id,
        user_id=current_user.id,
        project_id=project_id,
        details={"dataset_size": insight.dataset_size, "platform": platform},
        request=request,
    )
    await session.commit()
    return await _serialize_audience(session, content, insight)


@router.get(
    "/audience",
    response_model=list[AudienceInsightResponse],
    summary="List audience insights for a project",
)
async def list_audience_insights(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[AudienceInsightResponse]:
    await verify_project_access(project_id, current_user, session)
    contents = (
        (
            await session.execute(
                select(PublishedContent)
                .where(PublishedContent.project_id == project_id)
                .order_by(PublishedContent.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    out: list[AudienceInsightResponse] = []
    for content in contents:
        insight = (
            await session.execute(
                select(AudienceInsightRecord)
                .where(AudienceInsightRecord.content_id == content.id)
                .order_by(AudienceInsightRecord.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if insight is not None:
            out.append(await _serialize_audience(session, content, insight))
    return out


@router.get(
    "/audience/{content_id}",
    response_model=AudienceInsightResponse,
    summary="Retrieve audience insights for a published content item (FR-M6-03)",
)
async def get_audience_insight(
    content_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> AudienceInsightResponse:
    content = (
        await session.execute(select(PublishedContent).where(PublishedContent.id == content_id))
    ).scalar_one_or_none()
    if content is None:
        raise NotFoundError(f"Published content '{content_id}' not found.")
    await verify_project_access(content.project_id, current_user, session)
    insight = (
        await session.execute(
            select(AudienceInsightRecord)
            .where(AudienceInsightRecord.content_id == content.id)
            .order_by(AudienceInsightRecord.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if insight is None:
        raise NotFoundError("No audience insight available for this content.")
    return await _serialize_audience(session, content, insight)
