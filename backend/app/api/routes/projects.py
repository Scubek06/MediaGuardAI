"""Project management, summary dashboard, history, and async task polling."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.security import get_current_user, record_audit_log, verify_project_access
from app.db.session import get_db_session
from app.models.entities import (
    AITask,
    AudienceInsightRecord,
    ConflictRecord,
    Contract,
    MediaAsset,
    Project,
    PublishedContent,
    Report,
    User,
    VerificationRequest,
    VerificationResult,
)
from app.schemas.common import PaginatedResponse
from app.schemas.projects import (
    ProjectCreateRequest,
    ProjectHistoryResponse,
    ProjectResponse,
    ProjectSummaryResponse,
    TaskStatusResponse,
)

router = APIRouter(tags=["Projects & Tasks"])


@router.get(
    "/projects",
    response_model=PaginatedResponse[ProjectSummaryResponse],
    summary="List projects with clearance status and audience summary (FR-M6-01)",
)
async def list_projects(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> PaginatedResponse[ProjectSummaryResponse]:
    """List projects accessible to the current user with pagination (NFR-P-05)."""
    count_stmt = select(func.count(Project.id))
    list_stmt = select(Project)
    if current_user.role != "admin":
        count_stmt = count_stmt.where(Project.owner_id == current_user.id)
        list_stmt = list_stmt.where(Project.owner_id == current_user.id)

    total = (await session.execute(count_stmt)).scalar_one()
    projects = (
        (
            await session.execute(
                list_stmt.order_by(Project.created_at.desc()).limit(limit).offset(offset)
            )
        )
        .scalars()
        .all()
    )

    items: list[ProjectSummaryResponse] = []
    for proj in projects:
        media_count = (
            await session.execute(
                select(func.count(MediaAsset.id)).where(MediaAsset.project_id == proj.id)
            )
        ).scalar_one()
        contract_count = (
            await session.execute(
                select(func.count(Contract.id)).where(Contract.project_id == proj.id)
            )
        ).scalar_one()

        latest_ver = (
            await session.execute(
                select(VerificationResult)
                .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
                .where(VerificationRequest.project_id == proj.id)
                .order_by(VerificationResult.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        open_flags = (
            await session.execute(
                select(func.count(ConflictRecord.id))
                .join(VerificationResult, ConflictRecord.result_id == VerificationResult.id)
                .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
                .where(
                    VerificationRequest.project_id == proj.id,
                    ConflictRecord.review_status == "open",
                )
            )
        ).scalar_one()

        latest_insight = (
            await session.execute(
                select(AudienceInsightRecord)
                .join(PublishedContent, AudienceInsightRecord.content_id == PublishedContent.id)
                .where(PublishedContent.project_id == proj.id)
                .order_by(AudienceInsightRecord.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        audience_summary: dict[str, Any] | None = None
        if latest_insight is not None:
            audience_summary = {
                "dataset_size": latest_insight.dataset_size,
                "sentiment_distribution": latest_insight.sentiment_distribution,
                "top_topics": latest_insight.topics[:3],
                "degraded": latest_insight.degraded,
            }

        items.append(
            ProjectSummaryResponse(
                id=proj.id,
                name=proj.name,
                description=proj.description,
                owner_id=proj.owner_id,
                status=proj.status,
                created_at=proj.created_at,
                updated_at=proj.updated_at,
                media_count=media_count,
                contract_count=contract_count,
                open_flags_count=open_flags,
                clearance_status=(
                    latest_ver.overall_status if latest_ver is not None else "Pending review"
                ),
                audience_summary=audience_summary,
            )
        )

    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/projects",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new project",
)
async def create_project(
    payload: ProjectCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectResponse:
    """Create a project owned by the authenticated user."""
    project = Project(
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        owner_id=current_user.id,
        status="active",
    )
    session.add(project)
    await session.flush()
    await record_audit_log(
        session,
        action="project.created",
        resource_type="project",
        resource_id=project.id,
        user_id=current_user.id,
        project_id=project.id,
        details={"name": project.name},
        request=request,
    )
    await session.commit()
    await session.refresh(project)
    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        owner_id=project.owner_id,
        status=project.status,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get(
    "/projects/{project_id}",
    response_model=ProjectSummaryResponse,
    summary="Get project details and summary",
)
async def get_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectSummaryResponse:
    """Retrieve a single project after ownership verification."""
    project = await verify_project_access(project_id, current_user, session)
    media_count = (
        await session.execute(
            select(func.count(MediaAsset.id)).where(MediaAsset.project_id == project.id)
        )
    ).scalar_one()
    contract_count = (
        await session.execute(
            select(func.count(Contract.id)).where(Contract.project_id == project.id)
        )
    ).scalar_one()
    latest_ver = (
        await session.execute(
            select(VerificationResult)
            .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
            .where(VerificationRequest.project_id == project.id)
            .order_by(VerificationResult.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    open_flags = (
        await session.execute(
            select(func.count(ConflictRecord.id))
            .join(VerificationResult, ConflictRecord.result_id == VerificationResult.id)
            .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
            .where(
                VerificationRequest.project_id == project.id,
                ConflictRecord.review_status == "open",
            )
        )
    ).scalar_one()
    return ProjectSummaryResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        owner_id=project.owner_id,
        status=project.status,
        created_at=project.created_at,
        updated_at=project.updated_at,
        media_count=media_count,
        contract_count=contract_count,
        open_flags_count=open_flags,
        clearance_status=latest_ver.overall_status if latest_ver else "Pending review",
        audience_summary=None,
    )


@router.get(
    "/projects/{project_id}/history",
    response_model=ProjectHistoryResponse,
    summary="Retrieve project analysis history (FR-M6-10)",
)
async def get_project_history(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectHistoryResponse:
    """Return historical tasks, verifications, audience insights, and reports."""
    await verify_project_access(project_id, current_user, session)

    tasks = (
        (
            await session.execute(
                select(AITask)
                .where(AITask.project_id == project_id)
                .order_by(AITask.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    ver_rows = (
        (
            await session.execute(
                select(VerificationResult)
                .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
                .where(VerificationRequest.project_id == project_id)
                .order_by(VerificationResult.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    ins_rows = (
        (
            await session.execute(
                select(AudienceInsightRecord)
                .join(PublishedContent, AudienceInsightRecord.content_id == PublishedContent.id)
                .where(PublishedContent.project_id == project_id)
                .order_by(AudienceInsightRecord.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    rep_rows = (
        (
            await session.execute(
                select(Report)
                .where(Report.project_id == project_id)
                .order_by(Report.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )

    return ProjectHistoryResponse(
        project_id=project_id,
        tasks=[
            {
                "id": t.id,
                "task_type": t.task_type,
                "status": t.status,
                "progress": t.progress,
                "status_message": t.status_message,
                "created_at": t.created_at.isoformat(),
            }
            for t in tasks
        ],
        verifications=[
            {
                "id": v.id,
                "request_id": v.request_id,
                "overall_status": v.overall_status,
                "provider": v.provider,
                "model": v.model,
                "degraded": v.degraded,
                "created_at": v.created_at.isoformat(),
            }
            for v in ver_rows
        ],
        audience_insights=[
            {
                "id": a.id,
                "content_id": a.content_id,
                "dataset_size": a.dataset_size,
                "sentiment_distribution": a.sentiment_distribution,
                "degraded": a.degraded,
                "created_at": a.created_at.isoformat(),
            }
            for a in ins_rows
        ],
        reports=[
            {
                "id": r.id,
                "title": r.title,
                "report_type": r.report_type,
                "format": r.format,
                "created_at": r.created_at.isoformat(),
            }
            for r in rep_rows
        ],
    )


@router.get(
    "/tasks/{task_id}",
    response_model=TaskStatusResponse,
    summary="Poll background task status (NFR-P-04)",
)
async def get_task_status(
    task_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TaskStatusResponse:
    """Return durable task status after checking project ownership."""
    task = (await session.execute(select(AITask).where(AITask.id == task_id))).scalar_one_or_none()
    if task is None:
        raise NotFoundError(f"Task '{task_id}' not found.")
    proj = (
        await session.execute(select(Project).where(Project.id == task.project_id))
    ).scalar_one_or_none()
    if proj is not None and current_user.role != "admin" and proj.owner_id != current_user.id:
        raise ForbiddenError("You do not have permission to view this task.")
    return TaskStatusResponse(
        id=task.id,
        project_id=task.project_id,
        task_type=task.task_type,
        status=task.status,
        progress=task.progress,
        status_message=task.status_message,
        result_payload=task.result_payload,
        error_message=task.error_message,
        started_at=task.started_at,
        completed_at=task.completed_at,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )
