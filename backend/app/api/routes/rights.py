"""Module 3 routes: contract upload, extraction, confirmation, rights verification & flag review."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.rights_doc import RightsDocumentAnalysisAgent
from app.agents.rights_verify import RightsVerificationAgent
from app.api.dependencies import get_app_settings, get_llm_gateway
from app.core.config import Settings
from app.core.exceptions import NotFoundError, ValidationAppError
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
    ConflictRecord,
    Contract,
    ContractClause,
    ContractParty,
    LicenseDetail,
    MediaAsset,
    MediaMetadata,
    User,
    VerificationRequest,
    VerificationResult,
)
from app.rag.indexer import KnowledgeBaseIndexer
from app.schemas.contracts import OverallVerificationStatus
from app.schemas.rights import (
    ContractConfirmRequest,
    ContractResponse,
    FlagDecisionRequest,
    RightsVerifyRequest,
    VerificationResultResponse,
)
from app.utils.validation import CONTRACT_EXTENSIONS, validate_and_save_upload

router = APIRouter(tags=["Module 3: Rights & Contracts"])


def _serialize_clause(c: ContractClause) -> dict[str, Any]:
    return {
        "clause_id": c.id,
        "document_id": c.contract_id,
        "clause_type": c.clause_type,
        "clause_text": c.clause_text,
        "parties": c.parties,
        "owner": c.owner,
        "licence_type": c.licence_type,
        "territory": c.territory,
        "duration": c.duration,
        "start_date": c.start_date.isoformat() if c.start_date else None,
        "end_date": c.end_date.isoformat() if c.end_date else None,
        "exclusivity": c.exclusivity,
        "permitted_media": c.permitted_media,
        "commercial_rights": c.commercial_rights,
        "modification_rights": c.modification_rights,
        "attribution": c.attribution,
        "restrictions": c.restrictions,
        "renewal_termination": c.renewal_termination,
        "source_page": c.page_number,
        "text_span": c.span,
        "extraction_confidence": c.extraction_confidence,
        "review_status": c.review_status,
        "provider": c.provider,
        "model": c.model,
        "degraded": c.degraded,
    }


async def _serialize_contract(session: AsyncSession, contract: Contract) -> ContractResponse:
    clauses = (
        (
            await session.execute(
                select(ContractClause)
                .where(ContractClause.contract_id == contract.id)
                .order_by(ContractClause.page_number.asc())
            )
        )
        .scalars()
        .all()
    )
    return ContractResponse(
        id=contract.id,
        project_id=contract.project_id,
        title=contract.title,
        filename=contract.filename,
        document_type=contract.document_type,
        extraction_method=contract.extraction_method,
        page_count=contract.page_count,
        confidential=contract.confidential,
        status=contract.status,
        extracted_text_preview=(contract.extracted_text or "")[:1200],
        clauses=[_serialize_clause(c) for c in clauses],
        audit={
            "provider": contract.provider,
            "model": contract.model,
            "host": contract.host,
            "degraded": contract.degraded,
        },
        created_at=contract.created_at,
    )


@router.post(
    "/contracts/upload",
    response_model=ContractResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a rights document (PDF, DOCX, or image) (FR-M3-01)",
)
async def upload_contract(
    request: Request,
    project_id: str = Form(...),
    title: str = Form(...),
    confidential: bool = Form(default=False),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("rights_officer", "producer")),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> ContractResponse:
    await verify_project_access(project_id, current_user, session)
    saved = await validate_and_save_upload(
        file,
        storage_root=settings.storage_root,
        project_id=project_id,
        subdir="contracts",
        allowed=CONTRACT_EXTENSIONS,
        max_size_bytes=settings.max_upload_size_bytes,
    )
    contract = Contract(
        project_id=project_id,
        title=title.strip(),
        filename=saved.original_filename,
        file_path=str(saved.file_path),
        checksum_sha256=saved.checksum_sha256,
        confidential=confidential,
        status="uploaded",
    )
    session.add(contract)
    await session.flush()
    await record_audit_log(
        session,
        action="contract.uploaded",
        resource_type="contract",
        resource_id=contract.id,
        user_id=current_user.id,
        project_id=project_id,
        details={"filename": saved.original_filename, "confidential": confidential},
        request=request,
    )
    await session.commit()
    await session.refresh(contract)
    return await _serialize_contract(session, contract)


@router.get(
    "/contracts",
    response_model=list[ContractResponse],
    summary="List rights documents for a project",
)
async def list_contracts(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ContractResponse]:
    await verify_project_access(project_id, current_user, session)
    rows = (
        (
            await session.execute(
                select(Contract)
                .where(Contract.project_id == project_id)
                .order_by(Contract.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [await _serialize_contract(session, row) for row in rows]


@router.get(
    "/contracts/{contract_id}",
    response_model=ContractResponse,
    summary="Get contract extraction & clause details",
)
async def get_contract(
    contract_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ContractResponse:
    contract = (
        await session.execute(select(Contract).where(Contract.id == contract_id))
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError(f"Contract '{contract_id}' not found.")
    await verify_project_access(contract.project_id, current_user, session)
    return await _serialize_contract(session, contract)


@router.post(
    "/contracts/{contract_id}/analyze",
    response_model=ContractResponse,
    summary="Extract clauses with source page/span (FR-M3-02..06, FR-M3-13)",
)
async def analyze_contract(
    contract_id: str,
    current_user: User = Depends(require_roles("rights_officer", "producer")),
    settings: Settings = Depends(get_app_settings),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> ContractResponse:
    contract = (
        await session.execute(select(Contract).where(Contract.id == contract_id))
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError(f"Contract '{contract_id}' not found.")
    await verify_project_access(contract.project_id, current_user, session)

    task = AITask(
        project_id=contract.project_id,
        task_type="contract_analysis",
        status="running",
        progress=20,
        status_message="Extracting rights clauses",
        input_payload={"contract_id": contract.id},
        started_at=datetime.now(UTC),
    )
    session.add(task)
    await session.flush()

    agent = RightsDocumentAnalysisAgent(gateway=gateway, settings=settings)
    state = await agent.run(
        task_id=task.id,
        contract_id=contract.id,
        file_path=Path(contract.file_path),
        confidential=contract.confidential,
    )

    contract.document_type = str(state.get("document_type", "contract"))
    contract.extraction_method = str(state.get("extraction_method", "pymupdf"))
    contract.extracted_text = str(state.get("combined_text", ""))
    contract.page_count = max(1, len(state.get("pages", [])))
    contract.provider = str(state.get("provider", "local"))
    contract.model = str(state.get("model", "clause-extractor"))
    contract.host = str(state.get("host", "localhost"))
    contract.degraded = bool(state.get("degraded", False))
    contract.status = "extracted_pending_review"

    for old_c in (
        await session.execute(
            select(ContractClause).where(ContractClause.contract_id == contract.id)
        )
    ).scalars():
        await session.delete(old_c)
    for old_p in (
        await session.execute(select(ContractParty).where(ContractParty.contract_id == contract.id))
    ).scalars():
        await session.delete(old_p)
    for old_l in (
        await session.execute(select(LicenseDetail).where(LicenseDetail.contract_id == contract.id))
    ).scalars():
        await session.delete(old_l)

    seen_parties: set[str] = set()
    clause_records = state.get("clauses", [])
    texts_to_embed = [str(c.get("text_span", "")) for c in clause_records if c.get("text_span")]
    vectors: list[list[float]] = []
    embed_model = ""
    embed_host = ""
    if texts_to_embed:
        try:
            emb_res = await gateway.embed(texts=texts_to_embed, confidential=contract.confidential)
            vectors = list(emb_res.data.get("vectors", []))
            embed_model = str(emb_res.data.get("embedding_model", ""))
            embed_host = str(emb_res.data.get("embedding_host", ""))
        except Exception:
            vectors = []

    for idx, cl in enumerate(clause_records):
        vec = vectors[idx] if idx < len(vectors) else None
        start_dt = date.fromisoformat(cl["start_date"]) if cl.get("start_date") else None
        end_dt = date.fromisoformat(cl["end_date"]) if cl.get("end_date") else None
        session.add(
            ContractClause(
                contract_id=contract.id,
                clause_type=str(cl.get("clause_type", "general")),
                clause_text=str(cl.get("text_span", "")),
                parties=list(cl.get("parties", [])),
                owner=cl.get("owner"),
                licence_type=cl.get("licence_type"),
                territory=cl.get("territory"),
                duration=cl.get("duration"),
                start_date=start_dt,
                end_date=end_dt,
                exclusivity=cl.get("exclusivity"),
                permitted_media=list(cl.get("permitted_media", [])),
                commercial_rights=cl.get("commercial_rights"),
                modification_rights=cl.get("modification_rights"),
                attribution=cl.get("attribution"),
                restrictions=cl.get("restrictions"),
                renewal_termination=cl.get("renewal_termination"),
                page_number=int(cl.get("source_page", 1)),
                span=str(cl.get("text_span", "")),
                extraction_confidence=float(cl.get("extraction_confidence", 0.75)),
                review_status="extracted",
                embedding=vec,
                embedding_model=embed_model or None,
                embedding_host=embed_host or None,
                embedded_at=datetime.now(UTC) if vec is not None else None,
                provider=contract.provider,
                model=contract.model,
                host=contract.host,
                degraded=contract.degraded,
            )
        )
        for p_name in cl.get("parties", []):
            if p_name and p_name not in seen_parties:
                seen_parties.add(p_name)
                session.add(
                    ContractParty(
                        contract_id=contract.id, party_name=str(p_name), party_role="party"
                    )
                )

    task.status = "completed"
    task.progress = 100
    task.status_message = f"Extracted {len(clause_records)} clauses"
    task.completed_at = datetime.now(UTC)
    task.result_payload = {"contract_id": contract.id, "clauses_count": len(clause_records)}

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="RightsDocumentAnalysisAgent",
            action="analyze_contract",
            status="completed",
            provider=contract.provider,
            model=contract.model,
            host=contract.host,
            degraded=contract.degraded,
            input_ref=contract.id,
            output_ref=contract.id,
            fallback_events=list(state.get("fallback_events", [])),
        )
    )

    try:
        kb_summary = "\n".join(
            f"[Page {cl.get('source_page', 1)} | {cl.get('clause_type')}] {cl.get('text_span', '')}"
            for cl in clause_records
        )
        if kb_summary.strip():
            await KnowledgeBaseIndexer(gateway).index_source(
                session,
                project_id=contract.project_id,
                source_type="contract_clause",
                source_id=contract.id,
                document_type=contract.document_type,
                text=kb_summary,
                confidential=contract.confidential,
            )
    except Exception:
        pass

    await session.commit()
    await session.refresh(contract)
    return await _serialize_contract(session, contract)


@router.post(
    "/contracts/{contract_id}/confirm",
    response_model=ContractResponse,
    summary="Confirm or correct extracted contract clauses before verification (FR-M3-12)",
)
async def confirm_contract(
    contract_id: str,
    payload: ContractConfirmRequest,
    request: Request,
    current_user: User = Depends(require_roles("rights_officer")),
    session: AsyncSession = Depends(get_db_session),
) -> ContractResponse:
    contract = (
        await session.execute(select(Contract).where(Contract.id == contract_id))
    ).scalar_one_or_none()
    if contract is None:
        raise NotFoundError(f"Contract '{contract_id}' not found.")
    await verify_project_access(contract.project_id, current_user, session)

    clauses = (
        (
            await session.execute(
                select(ContractClause).where(ContractClause.contract_id == contract.id)
            )
        )
        .scalars()
        .all()
    )
    by_id = {c.id: c for c in clauses}

    for patch in payload.clauses:
        target = by_id.get(patch.clause_id)
        if target is None:
            raise ValidationAppError(f"Clause '{patch.clause_id}' does not belong to contract.")
        if patch.clause_type is not None:
            target.clause_type = patch.clause_type
        if patch.territory is not None:
            target.territory = patch.territory
        if patch.start_date is not None:
            target.start_date = patch.start_date
        if patch.end_date is not None:
            target.end_date = patch.end_date
        if patch.exclusivity is not None:
            target.exclusivity = patch.exclusivity
        if patch.permitted_media is not None:
            target.permitted_media = patch.permitted_media
        if patch.commercial_rights is not None:
            target.commercial_rights = patch.commercial_rights
        if patch.modification_rights is not None:
            target.modification_rights = patch.modification_rights
        if patch.restrictions is not None:
            target.restrictions = patch.restrictions
        if patch.text_span is not None:
            target.span = patch.text_span
            target.clause_text = patch.text_span
        target.review_status = patch.review_status

    if payload.confirm_all_remaining:
        for cl in clauses:
            if cl.review_status == "extracted":
                cl.review_status = "confirmed"

    contract.status = "confirmed"
    await record_audit_log(
        session,
        action="contract.confirmed",
        resource_type="contract",
        resource_id=contract.id,
        user_id=current_user.id,
        project_id=contract.project_id,
        details={"clauses_confirmed": len(clauses)},
        request=request,
    )
    await session.commit()
    await session.refresh(contract)
    return await _serialize_contract(session, contract)


async def _serialize_verification(
    session: AsyncSession,
    req: VerificationRequest,
    result: VerificationResult,
) -> VerificationResultResponse:
    conflicts = (
        (
            await session.execute(
                select(ConflictRecord)
                .where(ConflictRecord.result_id == result.id)
                .order_by(ConflictRecord.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return VerificationResultResponse(
        request_id=req.id,
        project_id=req.project_id,
        asset_id=req.asset_id,
        overall_status=cast(OverallVerificationStatus, result.overall_status),
        explanation=result.explanation,
        confidence=result.confidence,
        flags=[
            {
                "flag_id": c.id,
                "request_id": req.id,
                "asset_id": c.asset_item_id,
                "clause_ids": c.clause_ids,
                "flag_type": c.flag_type,
                "severity": c.severity,
                "evidence": c.evidence,
                "explanation": c.explanation,
                "confidence_note": c.confidence_note,
                "status": c.review_status,
                "reviewer": c.reviewer_name,
                "decision_note": c.decision_note,
                "decision_time": c.decision_at.isoformat() if c.decision_at else None,
                "provider": c.provider,
                "model": c.model,
                "degraded": c.degraded,
            }
            for c in conflicts
        ],
        audit={
            "provider": result.provider,
            "model": result.model,
            "host": result.host,
            "degraded": result.degraded,
            "fallback_events": result.fallback_events,
        },
        created_at=result.created_at,
    )


@router.post(
    "/rights/verify",
    response_model=VerificationResultResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run Rights Verification Agent across confirmed clauses & media inventory",
)
async def verify_rights(
    payload: RightsVerifyRequest,
    request: Request,
    current_user: User = Depends(require_roles("rights_officer", "producer")),
    settings: Settings = Depends(get_app_settings),
    gateway: LLMGateway = Depends(get_llm_gateway),
    session: AsyncSession = Depends(get_db_session),
) -> VerificationResultResponse:
    await verify_project_access(payload.project_id, current_user, session)
    asset = (
        await session.execute(select(MediaAsset).where(MediaAsset.id == payload.asset_id))
    ).scalar_one_or_none()
    if asset is None or asset.project_id != payload.project_id:
        raise NotFoundError(f"Media asset '{payload.asset_id}' not found in project.")

    meta = (
        await session.execute(select(MediaMetadata).where(MediaMetadata.asset_id == asset.id))
    ).scalar_one_or_none()

    # FR-M3-12: Only confirmed or human-corrected clauses are treated as approved!
    confirmed_clauses = (
        (
            await session.execute(
                select(ContractClause)
                .join(Contract, ContractClause.contract_id == Contract.id)
                .where(
                    Contract.project_id == payload.project_id,
                    ContractClause.review_status.in_(["confirmed", "corrected"]),
                )
            )
        )
        .scalars()
        .all()
    )

    territories = payload.territories or (meta.territories if meta else [])
    platforms = payload.platforms or (meta.platforms if meta else [])
    pub_date = payload.publication_date or (meta.release_date if meta else None)
    intended = meta.intended_use if meta else {}
    commercial = (
        payload.commercial
        if payload.commercial is not None
        else bool(intended.get("commercial", False))
    )
    modification_planned = (
        payload.modification_planned
        if payload.modification_planned is not None
        else bool(intended.get("modification_planned", False))
    )
    channels = payload.distribution_channels or list(intended.get("distribution_channels", []))

    ver_req = VerificationRequest(
        project_id=payload.project_id,
        asset_id=asset.id,
        intended_use={
            "commercial": commercial,
            "modification_planned": modification_planned,
            "distribution_channels": channels,
        },
        region=", ".join(territories) if territories else None,
        publication_date=pub_date,
        status="running",
        created_by=current_user.id,
    )
    session.add(ver_req)
    await session.flush()

    task = AITask(
        project_id=payload.project_id,
        task_type="rights_verification",
        status="running",
        progress=30,
        status_message="Verifying media inventory against confirmed clauses",
        input_payload={"request_id": ver_req.id, "asset_id": asset.id},
        started_at=datetime.now(UTC),
    )
    session.add(task)
    await session.flush()

    detected_assets = list(asset.content_profile.get("detected_elements", []))
    agent = RightsVerificationAgent(gateway=gateway, settings=settings)
    state = await agent.run(
        task_id=task.id,
        request_id=ver_req.id,
        asset_id=asset.id,
        detected_assets=detected_assets,
        clauses=[_serialize_clause(c) for c in confirmed_clauses],
        territories=territories,
        platforms=platforms,
        publication_date=pub_date,
        commercial=commercial,
        modification_planned=modification_planned,
        distribution_channels=channels,
        confidential=asset.confidential,
    )

    ver_res = VerificationResult(
        request_id=ver_req.id,
        overall_status=str(state.get("overall_status", "Pending review")),
        explanation=str(state.get("explanation", "")),
        confidence=float(state.get("confidence", 0.85)),
        provider=str(state.get("provider", "local")),
        model=str(state.get("model", "deterministic-rights-verifier")),
        host=str(state.get("host", "localhost")),
        degraded=bool(state.get("degraded", False)),
        fallback_events=list(state.get("fallback_events", [])),
    )
    session.add(ver_res)
    await session.flush()

    for flg in state.get("flags", []):
        session.add(
            ConflictRecord(
                result_id=ver_res.id,
                asset_item_id=str(flg.get("asset_id", asset.id)),
                clause_ids=list(flg.get("clause_ids", [])),
                flag_type=str(flg.get("flag_type", "ambiguous")),
                severity=str(flg.get("severity", "medium")),
                evidence=dict(flg.get("evidence", {})),
                explanation=str(flg.get("explanation", "")),
                confidence_note=flg.get("audit", {}).get("confidence_note"),
                review_status="open",
                provider=ver_res.provider,
                model=ver_res.model,
                host=ver_res.host,
                degraded=ver_res.degraded,
            )
        )

    ver_req.status = "completed"
    task.status = "completed"
    task.progress = 100
    task.status_message = f"Verification status: {ver_res.overall_status}"
    task.completed_at = datetime.now(UTC)
    task.result_payload = {"request_id": ver_req.id, "overall_status": ver_res.overall_status}

    session.add(
        AIAgentLog(
            task_id=task.id,
            agent_name="RightsVerificationAgent",
            action="verify_rights",
            status="completed",
            provider=ver_res.provider,
            model=ver_res.model,
            host=ver_res.host,
            degraded=ver_res.degraded,
            input_ref=ver_req.id,
            output_ref=ver_res.id,
            fallback_events=ver_res.fallback_events,
        )
    )
    await record_audit_log(
        session,
        action="rights.verified",
        resource_type="verification_request",
        resource_id=ver_req.id,
        user_id=current_user.id,
        project_id=payload.project_id,
        details={"overall_status": ver_res.overall_status},
        request=request,
    )
    await session.commit()
    return await _serialize_verification(session, ver_req, ver_res)


@router.get(
    "/rights",
    response_model=list[VerificationResultResponse],
    summary="List rights verification runs for a project",
)
async def list_rights_verifications(
    project_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[VerificationResultResponse]:
    await verify_project_access(project_id, current_user, session)
    reqs = (
        (
            await session.execute(
                select(VerificationRequest)
                .where(VerificationRequest.project_id == project_id)
                .order_by(VerificationRequest.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    out: list[VerificationResultResponse] = []
    for req in reqs:
        res = (
            await session.execute(
                select(VerificationResult).where(VerificationResult.request_id == req.id)
            )
        ).scalar_one_or_none()
        if res is not None:
            out.append(await _serialize_verification(session, req, res))
    return out


@router.get(
    "/rights/{request_id}",
    response_model=VerificationResultResponse,
    summary="Get verification result and review flags (FR-M6-02)",
)
async def get_rights_verification(
    request_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> VerificationResultResponse:
    req = (
        await session.execute(
            select(VerificationRequest).where(VerificationRequest.id == request_id)
        )
    ).scalar_one_or_none()
    if req is None:
        raise NotFoundError(f"Verification request '{request_id}' not found.")
    await verify_project_access(req.project_id, current_user, session)
    res = (
        await session.execute(
            select(VerificationResult).where(VerificationResult.request_id == req.id)
        )
    ).scalar_one_or_none()
    if res is None:
        raise NotFoundError("Verification result not yet available.")
    return await _serialize_verification(session, req, res)


@router.post(
    "/rights/{request_id}/decision",
    response_model=VerificationResultResponse,
    summary="Confirm or dismiss a verification flag in <=3 actions (FR-M3-10, NFR-U-01)",
)
async def submit_flag_decision(
    request_id: str,
    payload: FlagDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles("rights_officer")),
    session: AsyncSession = Depends(get_db_session),
) -> VerificationResultResponse:
    req = (
        await session.execute(
            select(VerificationRequest).where(VerificationRequest.id == request_id)
        )
    ).scalar_one_or_none()
    if req is None:
        raise NotFoundError(f"Verification request '{request_id}' not found.")
    await verify_project_access(req.project_id, current_user, session)

    res = (
        await session.execute(
            select(VerificationResult).where(VerificationResult.request_id == req.id)
        )
    ).scalar_one_or_none()
    if res is None:
        raise NotFoundError("Verification result not found.")

    conflict = (
        await session.execute(
            select(ConflictRecord).where(
                ConflictRecord.id == payload.conflict_id,
                ConflictRecord.result_id == res.id,
            )
        )
    ).scalar_one_or_none()
    if conflict is None:
        raise NotFoundError(f"Flag '{payload.conflict_id}' not found in verification result.")

    conflict.review_status = payload.decision
    conflict.reviewer_id = current_user.id
    conflict.reviewer_name = current_user.full_name
    conflict.decision_note = payload.note
    conflict.decision_at = datetime.now(UTC)

    await record_audit_log(
        session,
        action="rights.flag_decision",
        resource_type="conflict_record",
        resource_id=conflict.id,
        user_id=current_user.id,
        project_id=req.project_id,
        details={"decision": payload.decision, "request_id": request_id},
        request=request,
    )
    await session.commit()
    return await _serialize_verification(session, req, res)
