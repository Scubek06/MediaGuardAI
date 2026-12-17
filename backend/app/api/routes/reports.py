"""Module 6 routes: PDF/DOCX report generation, retrieval, and audited download."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.report_agent import ReportBuilderAgent
from app.api.dependencies import get_app_settings, get_llm_gateway
from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.core.gateway.router import LLMGateway
from app.core.security import get_current_user, record_audit_log, verify_project_access
from app.db.session import get_db_session
from app.models.entities import (
    AIAgentLog,
    AITask,
    AudienceInsightRecord,
    ConflictRecord,
    Contract,
    ContractClause,
    KBChunk,
    MediaAsset,
    MediaMetadata,
    PublishedContent,
    Recommendation,
    Report,
    User,
    VerificationRequest,
    VerificationResult,
)
from app.schemas.audience_rag_reports import ReportGenerateRequest, ReportResponse

router = APIRouter(tags=["Module 6: Reports"])


def _build_report_traceability(
    *,
    assets: Sequence[MediaAsset],
    contracts: Sequence[Contract],
    verification: VerificationResult | None,
    audience_analysis: AudienceInsightRecord | None,
    cited_chunks: Sequence[KBChunk],
) -> dict[str, Any]:
    """Build provenance only from records already scoped to the requested project."""
    return {
        "source_media_ids": [asset.id for asset in assets],
        "contract_ids": [contract.id for contract in contracts],
        "rights_verification_ids": [verification.id] if verification else [],
        "rights_verification_request_ids": [verification.request_id] if verification else [],
        "audience_analysis_ids": [audience_analysis.id] if audience_analysis else [],
        "rag_source_ids": [chunk.id for chunk in cited_chunks],
        "rag_sources": [
            {
                "chunk_id": chunk.id,
                "source_type": chunk.source_type,
                "source_id": chunk.source_id,
                "content_id": chunk.content_id,
                "clause_id": (
                    chunk.metadata_json.get("clause_id")
                    if isinstance(chunk.metadata_json, dict)
                    else None
                ),
            }
            for chunk in cited_chunks
        ],
    }


def _serialize_report(r: Report) -> ReportResponse:
    traceability = r.summary_json.get("traceability", {})
    if not isinstance(traceability, dict):
        traceability = {}
    return ReportResponse(
        id=r.id,
        project_id=r.project_id,
        task_id=traceability.get("task_id"),
        task_ids=traceability.get("task_ids", []),
        report_type=r.report_type,
        format=r.format,
        title=r.title,
        file_path=r.file_path,
        download_url=f"/api/reports/{r.id}/download",
        source_media_ids=traceability.get("source_media_ids", []),
        contract_ids=traceability.get("contract_ids", []),
        rights_verification_ids=traceability.get("rights_verification_ids", []),
        rights_verification_request_ids=traceability.get(
            "rights_verification_request_ids", []
        ),
        audience_analysis_ids=traceability.get("audience_analysis_ids", []),
        rag_source_ids=traceability.get("rag_source_ids", []),
        rag_sources=traceability.get("rag_sources", []),
        status="completed",
        summary_json=r.summary_json,
        audit={
            "provider": r.provider,
            "model": r.model,
            "host": r.host,
            "degraded": r.degraded,
        },
        created_at=r.created_at,
    )


@router.post(
    "/reports/generate",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a PDF or DOCX rights/audience report with audit appendix (FR-M6-05..12)",
)
async def generate_report(
    payload: ReportGenerateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> ReportResponse:
    project = await verify_project_access(payload.project_id, current_user, session)

    assets = (
        (await session.execute(select(MediaAsset).where(MediaAsset.project_id == project.id)))
        .scalars()
        .all()
    )
    contracts = (
        (await session.execute(select(Contract).where(Contract.project_id == project.id)))
        .scalars()
        .all()
    )
    metas = (
        (
            await session.execute(
                select(MediaMetadata)
                .join(MediaAsset, MediaMetadata.asset_id == MediaAsset.id)
                .where(MediaAsset.project_id == project.id)
            )
        )
        .scalars()
        .all()
    )
    clauses = (
        (
            await session.execute(
                select(ContractClause)
                .join(Contract, ContractClause.contract_id == Contract.id)
                .where(Contract.project_id == project.id)
            )
        )
        .scalars()
        .all()
    )
    latest_ver = (
        await session.execute(
            select(VerificationResult)
            .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
            .where(VerificationRequest.project_id == project.id)
            .order_by(VerificationResult.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    flags = (
        (
            await session.execute(
                select(ConflictRecord).where(ConflictRecord.result_id == latest_ver.id)
            )
        )
        .scalars()
        .all()
        if latest_ver
        else []
    )

    latest_insight = (
        await session.execute(
            select(AudienceInsightRecord)
            .join(PublishedContent, AudienceInsightRecord.content_id == PublishedContent.id)
            .where(PublishedContent.project_id == project.id)
            .order_by(AudienceInsightRecord.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    pub_content = (
        (
            await session.execute(
                select(PublishedContent).where(PublishedContent.id == latest_insight.content_id)
            )
        ).scalar_one_or_none()
        if latest_insight
        else None
    )

    recs = (
        (
            await session.execute(
                select(Recommendation)
                .where(Recommendation.project_id == project.id)
                .order_by(Recommendation.created_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    cited_chunk_ids = {
        evidence_id
        for recommendation in recs
        for evidence_id in recommendation.supporting_evidence_ids
        if isinstance(evidence_id, str)
    }
    cited_chunks = (
        (
            await session.execute(
                select(KBChunk).where(
                    KBChunk.project_id == project.id,
                    KBChunk.id.in_(cited_chunk_ids),
                )
            )
        )
        .scalars()
        .all()
        if cited_chunk_ids
        else []
    )
    traceability = _build_report_traceability(
        assets=assets,
        contracts=contracts,
        verification=latest_ver,
        audience_analysis=latest_insight,
        cited_chunks=cited_chunks,
    )

    task = AITask(
        project_id=project.id,
        task_type="report_generation",
        status="running",
        progress=10,
        status_message="Generating report",
        input_payload=traceability,
        started_at=datetime.now(UTC),
    )
    session.add(task)
    await session.flush()
    traceability = {**traceability, "task_id": task.id, "task_ids": [task.id]}
    await session.commit()

    rights_data: dict[str, Any] = {
        "overall_status": latest_ver.overall_status if latest_ver else "Pending review",
        "intended_use_summary": (
            str(metas[0].intended_use) if metas else "No intended use metadata entered"
        ),
        "human_review_summary": (
            f"Open: {sum(1 for f in flags if f.review_status == 'open')}, "
            f"Confirmed: {sum(1 for f in flags if f.review_status == 'confirmed')}, "
            f"Dismissed: {sum(1 for f in flags if f.review_status == 'dismissed')}"
        ),
        "assets": [{"id": a.id, "filename": a.filename, "file_type": a.file_type} for a in assets],
        "clauses": [
            {
                "clause_type": c.clause_type,
                "territory": c.territory,
                "source_page": c.page_number,
                "text_span": c.span,
                "review_status": c.review_status,
            }
            for c in clauses
        ],
        "flags": [
            {
                "flag_type": f.flag_type,
                "severity": f.severity,
                "status": f.review_status,
                "explanation": f.explanation,
                "evidence": f.evidence,
            }
            for f in flags
        ],
    }

    audience_data: dict[str, Any] = (
        {
            "source": latest_insight.source,
            "content_title": pub_content.title if pub_content else "Published Content",
            "period": latest_insight.period,
            "dataset_size": latest_insight.dataset_size,
            "sentiment_distribution": latest_insight.sentiment_distribution,
            "language_mix": latest_insight.language_mix,
            "topics": latest_insight.topics,
            "complaints": latest_insight.complaints,
            "suggestions": latest_insight.suggestions,
            "summary": latest_insight.summary,
            "limitations": latest_insight.limitations,
        }
        if latest_insight
        else {}
    )

    audit_appendix: list[dict[str, Any]] = []
    for a in assets:
        audit_appendix.append(
            {
                "component": f"MediaAsset ({a.filename})",
                "provider": a.provider,
                "model": a.model,
                "host": a.host,
                "degraded": a.degraded,
            }
        )
    if latest_ver:
        audit_appendix.append(
            {
                "component": "RightsVerificationAgent",
                "provider": latest_ver.provider,
                "model": latest_ver.model,
                "host": latest_ver.host,
                "degraded": latest_ver.degraded,
            }
        )
    if latest_insight:
        audit_appendix.append(
            {
                "component": "AudienceIntelligenceAgent",
                "provider": latest_insight.provider,
                "model": latest_insight.model,
                "host": latest_insight.host,
                "degraded": latest_insight.degraded,
            }
        )

    output_dir = settings.storage_root / "projects" / project.id / "reports"
    builder = ReportBuilderAgent(gateway=gateway)
    try:
        file_path, provider, model, host, degraded = await builder.generate_report(
            output_dir=output_dir,
            project_name=project.name,
            report_type=payload.report_type,
            fmt=payload.format,
            rights_data=rights_data,
            audience_data=audience_data,
            recommendations=[
                {
                    "text": r.text,
                    "supporting_evidence_ids": [
                        evidence_id
                        for evidence_id in r.supporting_evidence_ids
                        if evidence_id in traceability["rag_source_ids"]
                    ],
                }
                for r in recs
            ],
            audit_appendix=audit_appendix,
        )
    except Exception as exc:
        task.status = "failed"
        task.progress = 100
        task.status_message = "Report generation failed"
        task.error_message = f"Report generation failed ({type(exc).__name__})."
        task.completed_at = datetime.now(UTC)
        await session.commit()
        raise

    title = payload.title or f"{project.name} — {payload.report_type.title()} Report"
    report = Report(
        project_id=project.id,
        report_type=payload.report_type,
        format=payload.format,
        title=title,
        file_path=str(file_path),
        generated_by=current_user.id,
        summary_json={
            "overall_status": rights_data["overall_status"],
            "flags_count": len(flags),
            "dataset_size": audience_data.get("dataset_size", 0),
            "traceability": traceability,
        },
        provider=provider,
        model=model,
        host=host,
        degraded=degraded,
    )
    session.add(report)
    await session.flush()
    task.status = "completed"
    task.progress = 100
    task.status_message = "Report generated"
    task.result_payload = {
        "report_id": report.id,
        "rag_source_ids": traceability["rag_source_ids"],
        "rag_sources": traceability["rag_sources"],
        "degraded": degraded,
    }
    task.completed_at = datetime.now(UTC)

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="ReportAgent",
            action="generate_report",
            status="completed",
            provider=provider,
            model=model,
            host=host,
            degraded=degraded,
            input_ref=project.id,
            output_ref=report.id,
        )
    )
    await record_audit_log(
        session,
        action="report.generated",
        resource_type="report",
        resource_id=report.id,
        user_id=current_user.id,
        project_id=project.id,
        details={"format": payload.format, "report_type": payload.report_type},
        request=request,
    )
    await session.commit()
    await session.refresh(report)
    return _serialize_report(report)


@router.get(
    "/reports",
    response_model=list[ReportResponse],
    summary="List generated reports for a project",
)
async def list_reports(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ReportResponse]:
    await verify_project_access(project_id, current_user, session)
    rows = (
        (
            await session.execute(
                select(Report)
                .where(Report.project_id == project_id)
                .order_by(Report.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_serialize_report(r) for r in rows]


@router.get(
    "/reports/{report_id}",
    response_model=ReportResponse,
    summary="Retrieve report metadata (FR-M6-08)",
)
async def get_report(
    report_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ReportResponse:
    report = (
        await session.execute(select(Report).where(Report.id == report_id))
    ).scalar_one_or_none()
    if report is None:
        raise NotFoundError(f"Report '{report_id}' not found.")
    await verify_project_access(report.project_id, current_user, session)
    return _serialize_report(report)


@router.get(
    "/reports/{report_id}/download",
    summary="Download generated PDF/DOCX report and log audit event (FR-M6-08)",
)
async def download_report(
    report_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> FileResponse:
    report = (
        await session.execute(select(Report).where(Report.id == report_id))
    ).scalar_one_or_none()
    if report is None:
        raise NotFoundError(f"Report '{report_id}' not found.")
    await verify_project_access(report.project_id, current_user, session)

    file_path = Path(report.file_path)
    if not file_path.exists():
        raise NotFoundError("Report file missing from storage.")

    await record_audit_log(
        session,
        action="report.downloaded",
        resource_type="report",
        resource_id=report.id,
        user_id=current_user.id,
        project_id=report.project_id,
        details={"format": report.format},
        request=request,
    )
    await session.commit()

    media_type = (
        "application/pdf"
        if report.format == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return FileResponse(path=str(file_path), filename=file_path.name, media_type=media_type)
