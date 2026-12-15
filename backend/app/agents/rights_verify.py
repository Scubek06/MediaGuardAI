"""Rights Verification Agent (Module 3b) comparing MediaAssetInventory vs ClauseRecords."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal, TypedDict

from ai_engine.prompts.templates import RIGHTS_VERIFICATION_SYSTEM_PROMPT, wrap_untrusted_content
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agents.checkpointer import get_graph_checkpointer
from app.core.config import Settings
from app.core.gateway.router import LLMGateway
from app.schemas.contracts import (
    AuditFields,
    FlagEvidence,
    FlagType,
    OverallVerificationStatus,
    VerificationFlag,
)


class _LLMFlagCheck(BaseModel):
    additional_flags: list[dict[str, Any]] = Field(default_factory=list)
    summary_explanation: str = ""


class VerificationWorkflowState(TypedDict, total=False):
    request_id: str
    asset_id: str
    detected_assets: list[dict[str, Any]]
    clauses: list[dict[str, Any]]
    territories: list[str]
    platforms: list[str]
    publication_date: str | None
    commercial: bool
    modification_planned: bool
    distribution_channels: list[str]
    flags: list[dict[str, Any]]
    overall_status: str
    explanation: str
    confidence: float
    provider: str
    model: str
    host: str
    degraded: bool
    fallback_events: list[dict[str, Any]]


class RightsVerificationAgent:
    """Compares detected media assets against confirmed contract clauses (FR-M3-07..14)."""

    def __init__(self, gateway: LLMGateway, settings: Settings) -> None:
        self.gateway = gateway
        self.settings = settings

    async def run(
        self,
        *,
        task_id: str,
        request_id: str,
        asset_id: str,
        detected_assets: list[dict[str, Any]],
        clauses: list[dict[str, Any]],
        territories: list[str],
        platforms: list[str],
        publication_date: date | None,
        commercial: bool,
        modification_planned: bool,
        distribution_channels: list[str],
        confidential: bool = False,
    ) -> VerificationWorkflowState:
        builder = StateGraph(VerificationWorkflowState)
        builder.add_node("rule_verification", self._node_rule_verification)
        builder.add_node("llm_review", self._node_llm_review)
        builder.add_edge(START, "rule_verification")
        builder.add_edge("rule_verification", "llm_review")
        builder.add_edge("llm_review", END)

        initial: VerificationWorkflowState = {
            "request_id": request_id,
            "asset_id": asset_id,
            "detected_assets": detected_assets,
            "clauses": clauses,
            "territories": territories,
            "platforms": platforms,
            "publication_date": publication_date.isoformat() if publication_date else None,
            "commercial": commercial,
            "modification_planned": modification_planned,
            "distribution_channels": distribution_channels,
            "fallback_events": [],
        }

        async with get_graph_checkpointer(self.settings) as checkpointer:
            compiled = builder.compile(checkpointer=checkpointer)
            raw_result = await compiled.ainvoke(
                initial,
                config={"configurable": {"thread_id": f"verify-{task_id}"}},
            )
            return dict(raw_result)  # type: ignore[return-value]

    async def _node_rule_verification(self, state: VerificationWorkflowState) -> dict[str, Any]:
        assets = state.get("detected_assets", [])
        clauses = state.get("clauses", [])
        pub_raw = state.get("publication_date")
        pub_date = date.fromisoformat(pub_raw) if pub_raw else date.today()
        req_territories = [t.strip().lower() for t in state.get("territories", []) if t.strip()]
        req_channels = [
            c.strip().lower()
            for c in (state.get("distribution_channels", []) + state.get("platforms", []))
            if c.strip()
        ]
        commercial = bool(state.get("commercial", False))
        mod_planned = bool(state.get("modification_planned", False))

        local_audit = AuditFields(
            provider="local",
            model="deterministic-rights-verifier",
            host="localhost",
            degraded=False,
            confidence_note="Rule-based verification against confirmed clauses.",
        )

        flags: list[VerificationFlag] = []

        if not clauses:
            for item in assets or [{"asset_id": state["asset_id"], "description": "Primary asset"}]:
                flags.append(
                    VerificationFlag(
                        flag_id=f"flg-{uuid.uuid4().hex[:8]}",
                        request_id=state["request_id"],
                        asset_id=str(item.get("asset_id", state["asset_id"])),
                        clause_ids=[],
                        flag_type="insufficient_evidence",
                        severity="high",
                        evidence=FlagEvidence(
                            media_timestamp=item.get("timestamp_range"),
                            span="No confirmed rights clauses available in project.",
                        ),
                        explanation=(
                            "No confirmed contract or licence clauses cover this element. "
                            "Human review required before publication (decision support only)."
                        ),
                        overall_status="Missing information",
                        audit=local_audit,
                    )
                )
            return {
                "flags": [f.model_dump(mode="json") for f in flags],
                "overall_status": "Missing information",
                "explanation": (
                    "Insufficient confirmed rights documentation to evaluate clearance. "
                    "This assessment is decision support only, not legal advice."
                ),
                "confidence": 0.9,
            }

        # Check every clause against release parameters and intended use
        for item in assets or [{"asset_id": state["asset_id"], "description": "Primary asset"}]:
            item_id = str(item.get("asset_id", state["asset_id"]))
            ts_range = item.get("timestamp_range")
            item_flagged = False

            for cl in clauses:
                cl_id = str(cl["clause_id"])
                doc_id = str(cl["document_id"])
                page = int(cl.get("source_page", 1))
                span = str(cl.get("text_span", ""))[:280]

                # 1. Expiry check
                end_raw = cl.get("end_date")
                if end_raw:
                    end_dt = date.fromisoformat(str(end_raw))
                    if end_dt < pub_date:
                        item_flagged = True
                        flags.append(
                            self._make_flag(
                                state["request_id"],
                                item_id,
                                [cl_id],
                                "expired",
                                "critical",
                                FlagEvidence(
                                    document_id=doc_id,
                                    page=page,
                                    span=span,
                                    media_timestamp=ts_range,
                                ),
                                f"Licence term ended on {end_dt.isoformat()}, "
                                f"prior to target release date {pub_date.isoformat()}.",
                                local_audit,
                            )
                        )

                # 2. Territory mismatch
                cl_territory = str(cl.get("territory") or "").strip().lower()
                if (
                    cl_territory
                    and "worldwide" not in cl_territory
                    and "global" not in cl_territory
                    and req_territories
                    and not any(t in cl_territory for t in req_territories)
                ):
                    item_flagged = True
                    flags.append(
                        self._make_flag(
                            state["request_id"],
                            item_id,
                            [cl_id],
                            "territory_mismatch",
                            "high",
                            FlagEvidence(
                                document_id=doc_id,
                                page=page,
                                span=span,
                                media_timestamp=ts_range,
                            ),
                            f"Clause territory '{cl.get('territory')}' does not match "
                            f"planned territories {state.get('territories')}.",
                            local_audit,
                        )
                    )

                # 3. Commercial rights restriction (FR-M3-07, IT-15)
                if commercial and cl.get("commercial_rights") is False:
                    item_flagged = True
                    flags.append(
                        self._make_flag(
                            state["request_id"],
                            item_id,
                            [cl_id],
                            "media_not_permitted",
                            "high",
                            FlagEvidence(
                                document_id=doc_id,
                                page=page,
                                span=span,
                                media_timestamp=ts_range,
                            ),
                            "Intended use is commercial, but cited clause restricts "
                            "or prohibits commercial use.",
                            local_audit,
                        )
                    )

                # 4. Modification rights restriction (IT-15)
                if mod_planned and cl.get("modification_rights") is False:
                    item_flagged = True
                    flags.append(
                        self._make_flag(
                            state["request_id"],
                            item_id,
                            [cl_id],
                            "media_not_permitted",
                            "high",
                            FlagEvidence(
                                document_id=doc_id,
                                page=page,
                                span=span,
                                media_timestamp=ts_range,
                            ),
                            "Modifications are planned, but cited clause prohibits "
                            "modifications or derivative works.",
                            local_audit,
                        )
                    )

                # 5. Permitted media/channel check
                permitted = [str(m).lower() for m in cl.get("permitted_media", [])]
                if permitted and req_channels and not any(ch in permitted for ch in req_channels):
                    item_flagged = True
                    flags.append(
                        self._make_flag(
                            state["request_id"],
                            item_id,
                            [cl_id],
                            "media_not_permitted",
                            "medium",
                            FlagEvidence(
                                document_id=doc_id,
                                page=page,
                                span=span,
                                media_timestamp=ts_range,
                            ),
                            f"Distribution channels {req_channels} are not explicitly listed "
                            f"in permitted media {permitted}.",
                            local_audit,
                        )
                    )

                # 6. Exclusivity notice
                if str(cl.get("exclusivity") or "").lower() == "exclusive":
                    flags.append(
                        self._make_flag(
                            state["request_id"],
                            item_id,
                            [cl_id],
                            "exclusivity_conflict",
                            "medium",
                            FlagEvidence(
                                document_id=doc_id,
                                page=page,
                                span=span,
                                media_timestamp=ts_range,
                            ),
                            "Clause specifies exclusivity terms; confirm no conflicting "
                            "third-party grant exists.",
                            local_audit,
                        )
                    )

            if not item_flagged and item.get("asset_type") in ("music", "logo", "person"):
                flags.append(
                    self._make_flag(
                        state["request_id"],
                        item_id,
                        [str(c["clause_id"]) for c in clauses[:2]],
                        "ambiguous",
                        "medium",
                        FlagEvidence(
                            document_id=str(clauses[0]["document_id"]),
                            page=int(clauses[0].get("source_page", 1)),
                            span=str(clauses[0].get("text_span", ""))[:200],
                            media_timestamp=ts_range,
                        ),
                        f"Detected {item.get('asset_type')} element requires human verification "
                        "that cited clauses explicitly cover it.",
                        local_audit,
                    )
                )

        overall = self._determine_overall_status(flags)
        for f in flags:
            f.overall_status = overall

        return {
            "flags": [f.model_dump(mode="json") for f in flags],
            "overall_status": overall,
            "explanation": self._overall_explanation(overall, len(flags)),
            "confidence": 0.85,
            "provider": "local",
            "model": "deterministic-rights-verifier",
            "host": "localhost",
            "degraded": False,
        }

    async def _node_llm_review(self, state: VerificationWorkflowState) -> dict[str, Any]:
        """Optionally enrich explanation via LLMGateway while keeping disclaimers."""
        prompt = wrap_untrusted_content(
            f"Overall rule status: {state.get('overall_status')}\n"
            f"Flags count: {len(state.get('flags', []))}\n"
            f"Flags: {state.get('flags', [])[:5]}",
            source_label="verification_summary",
        )
        try:
            res = await self.gateway.generate_json(
                system_prompt=RIGHTS_VERIFICATION_SYSTEM_PROMPT,
                user_prompt=(
                    "Review these preliminary flags and return JSON with 'additional_flags' ([]) "
                    "and 'summary_explanation' (non-legal decision support summary).\n\n"
                    f"{prompt}"
                ),
                schema_model=_LLMFlagCheck,
                confidential=True,  # Enforce confidential-safe routing for contract verification
            )
            parsed: _LLMFlagCheck = res.data
            explanation = parsed.summary_explanation or state.get("explanation", "")
            if "not legal advice" not in explanation.lower():
                explanation = (
                    f"{explanation} (Decision support for human review only, not legal advice.)"
                )
            return {
                "explanation": explanation,
                "provider": res.provider,
                "model": res.model,
                "host": res.host,
                "degraded": res.degraded,
                "fallback_events": [f.model_dump(mode="json") for f in res.fallback_events],
            }
        except Exception:
            return {}

    @staticmethod
    def _make_flag(
        request_id: str,
        asset_id: str,
        clause_ids: list[str],
        flag_type: FlagType,
        severity: Literal["low", "medium", "high", "critical"],
        evidence: FlagEvidence,
        explanation: str,
        audit: AuditFields,
    ) -> VerificationFlag:
        return VerificationFlag(
            flag_id=f"flg-{uuid.uuid4().hex[:8]}",
            request_id=request_id,
            asset_id=asset_id,
            clause_ids=clause_ids,
            flag_type=flag_type,
            severity=severity,
            evidence=evidence,
            explanation=explanation,
            status="open",
            audit=audit,
        )

    @staticmethod
    def _determine_overall_status(flags: list[VerificationFlag]) -> OverallVerificationStatus:
        types = {f.flag_type for f in flags}
        if "expired" in types:
            return "Expired licence"
        if "territory_mismatch" in types or "media_not_permitted" in types:
            return "Restricted"
        if "no_rights_found" in types or "insufficient_evidence" in types:
            return "Missing information"
        if "exclusivity_conflict" in types or "ambiguous" in types:
            return "Potential conflict"
        if flags:
            return "Pending review"
        return "Clear based on available records"

    @staticmethod
    def _overall_explanation(status: OverallVerificationStatus, flag_count: int) -> str:
        if status == "Clear based on available records":
            return (
                "No conflicts were detected in the confirmed clauses for the specified "
                "intended use. Clear based on available records — decision support for "
                "human review only, not legal advice or a legal guarantee."
            )
        return (
            f"Verification completed with overall status '{status}' and {flag_count} flag(s) "
            "requiring human review. Findings are decision support only, not legal advice."
        )
