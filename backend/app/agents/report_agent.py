"""Report Agent (Module 6): PDF (ReportLab) & DOCX (python-docx) export (FR-M6-05..12)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.core.gateway.router import LLMGateway

MANDATORY_LEGAL_DISCLAIMER = (
    "DECISION SUPPORT DISCLAIMER: All rights clearance findings, similarity indicators, and "
    "recommendations in this report provide decision support for human review only. They do NOT "
    "constitute legal advice, legal opinions, or automated publish/block decisions. Even a status "
    "of 'Clear based on available records' is not a legal guarantee."
)


class ReportBuilderAgent:
    """Generates structured PDF and DOCX rights & audience reports with audit appendices."""

    def __init__(self, gateway: LLMGateway) -> None:
        self.gateway = gateway

    async def generate_report(
        self,
        *,
        output_dir: Path,
        project_name: str,
        report_type: str,
        fmt: str,
        rights_data: dict[str, Any],
        audience_data: dict[str, Any],
        recommendations: list[dict[str, Any]],
        audit_appendix: list[dict[str, Any]],
    ) -> tuple[Path, str, str, str, bool]:
        """Build PDF or DOCX report file and return (path, provider, model, host, degraded)."""
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        file_id = uuid.uuid4().hex[:8]
        filename = f"mediaguard_{report_type}_{stamp}_{file_id}.{fmt}"
        target_path = output_dir / filename

        narrative, provider, model, host, degraded = await self._compose_narrative(
            project_name=project_name,
            report_type=report_type,
            rights_data=rights_data,
            audience_data=audience_data,
        )

        sections = self._build_sections(
            project_name=project_name,
            report_type=report_type,
            narrative=narrative,
            rights_data=rights_data,
            audience_data=audience_data,
            recommendations=recommendations,
            audit_appendix=audit_appendix,
        )

        if fmt == "pdf":
            self._write_pdf(target_path, sections)
        elif fmt == "docx":
            self._write_docx(target_path, sections)
        else:
            raise ValueError(f"Unsupported report format: {fmt}")

        return target_path, provider, model, host, degraded

    async def _compose_narrative(
        self,
        *,
        project_name: str,
        report_type: str,
        rights_data: dict[str, Any],
        audience_data: dict[str, Any],
    ) -> tuple[str, str, str, str, bool]:
        prompt = (
            f"Write a concise 1-paragraph executive summary for a MediaGuard AI {report_type} "
            f"report on project '{project_name}'. Never give legal advice.\n"
            f"Rights summary: {rights_data.get('overall_status', 'N/A')} "
            f"({len(rights_data.get('flags', []))} flags).\n"
            f"Audience summary: {audience_data.get('dataset_size', 0)} comments, "
            f"sentiment={audience_data.get('sentiment_distribution', {})}."
        )
        try:
            res = await self.gateway.generate_text(
                system_prompt=(
                    "You are the MediaGuard AI Report Agent. Write objective executive summaries "
                    "for human reviewers without legal conclusions."
                ),
                user_prompt=prompt,
                confidential=True,
            )
            return str(res.data).strip(), res.provider, res.model, res.host, res.degraded
        except Exception:
            fallback = (
                f"Executive Summary for {project_name} ({report_type} report): "
                f"Rights status is '{rights_data.get('overall_status', 'Pending review')}' with "
                f"{len(rights_data.get('flags', []))} verification flag(s). "
                f"Audience dataset comprises {audience_data.get('dataset_size', 0)} valid comments."
            )
            return fallback, "local", "reportlab-docx-builder", "localhost", True

    def _build_sections(
        self,
        *,
        project_name: str,
        report_type: str,
        narrative: str,
        rights_data: dict[str, Any],
        audience_data: dict[str, Any],
        recommendations: list[dict[str, Any]],
        audit_appendix: list[dict[str, Any]],
    ) -> list[tuple[str, list[str]]]:
        sections: list[tuple[str, list[str]]] = [
            (
                f"MediaGuard AI — {report_type.title()} Report: {project_name}",
                [
                    f"Generated at (UTC): {datetime.now(UTC).isoformat()}",
                    MANDATORY_LEGAL_DISCLAIMER,
                    narrative,
                ],
            )
        ]

        if report_type in ("rights", "combined"):
            flags = rights_data.get("flags", [])
            clauses = rights_data.get("clauses", [])
            assets = rights_data.get("assets", [])
            rights_lines = [
                f"Overall Verification Status: "
                f"{rights_data.get('overall_status', 'Pending review')}",
                f"Media Assets & Intended Use: {len(assets)} asset(s) — "
                f"{rights_data.get('intended_use_summary', 'Not specified')}",
                f"Extracted & Confirmed Clauses: {len(clauses)} clause(s)",
                f"Human Review Status: "
                f"{rights_data.get('human_review_summary', 'Pending reviewer action')}",
            ]
            for cl in clauses[:15]:
                rights_lines.append(
                    f"Clause [{cl.get('review_status')}] (Page {cl.get('source_page')}): "
                    f"{cl.get('clause_type')} | Territory: {cl.get('territory') or 'N/A'} | "
                    f"Span: {str(cl.get('text_span', ''))[:180]}"
                )
            for fl in flags[:20]:
                ev = fl.get("evidence", {})
                rights_lines.append(
                    f"Flag [{fl.get('status')}] ({fl.get('severity')} / {fl.get('flag_type')}): "
                    f"{fl.get('explanation')} | Evidence: doc={ev.get('document_id')}, "
                    f"page={ev.get('page')}, ts={ev.get('media_timestamp')}, "
                    f"span={str(ev.get('span', ''))[:140]}"
                )
            sections.append(("Rights Clearance Findings & Evidence (FR-M6-11)", rights_lines))

        if report_type in ("audience", "combined"):
            aud_lines = [
                f"Platform & Content: {audience_data.get('source', 'N/A')} / "
                f"{audience_data.get('content_title', 'N/A')}",
                f"Collection Period: {audience_data.get('period', 'N/A')}",
                f"Dataset Size (valid comments): {audience_data.get('dataset_size', 0)}",
                f"Sentiment Distribution (%): {audience_data.get('sentiment_distribution', {})}",
                f"Language Mix (%): {audience_data.get('language_mix', {})}",
                f"Top Topics: {', '.join(audience_data.get('topics', [])) or 'None'}",
                f"Key Complaints: {'; '.join(audience_data.get('complaints', [])) or 'None'}",
                f"Audience Suggestions: "
                f"{'; '.join(audience_data.get('suggestions', [])) or 'None'}",
                f"Summary: {audience_data.get('summary', 'No audience summary available.')}",
                f"Analysis Limitations: "
                f"{audience_data.get('limitations', 'Standard NLP limitations apply.')}",
            ]
            sections.append(("Audience Intelligence & Metrics (FR-M6-12)", aud_lines))

        rec_lines = [
            f"- {r.get('text')} "
            f"(Evidence IDs: {', '.join(r.get('supporting_evidence_ids', [])) or 'None'})"
            for r in recommendations[:10]
        ] or ["No grounded recommendations recorded for this project yet."]
        sections.append(("Evidence-Grounded Recommendations", rec_lines))

        app_lines = [
            f"- {row.get('component')}: provider={row.get('provider')}, model={row.get('model')}, "
            f"host={row.get('host')}, degraded={row.get('degraded')}"
            for row in audit_appendix
        ] or ["- No model executions logged yet."]
        sections.append(("Appendix: Provider, Model & Degraded-Mode Audit (FR-M6-05)", app_lines))
        return sections

    @staticmethod
    def _write_pdf(target_path: Path, sections: list[tuple[str, list[str]]]) -> None:
        styles = getSampleStyleSheet()
        doc = SimpleDocTemplate(str(target_path), pagesize=A4)
        story: list[Any] = []
        for idx, (heading, lines) in enumerate(sections):
            style = styles["Title"] if idx == 0 else styles["Heading2"]
            story.append(Paragraph(heading.replace("&", "&amp;"), style))
            story.append(Spacer(1, 8))
            for line in lines:
                safe = str(line).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                story.append(Paragraph(safe, styles["BodyText"]))
                story.append(Spacer(1, 5))
            story.append(Spacer(1, 10))
        doc.build(story)

    @staticmethod
    def _write_docx(target_path: Path, sections: list[tuple[str, list[str]]]) -> None:
        doc = Document()
        for idx, (heading, lines) in enumerate(sections):
            doc.add_heading(heading, level=0 if idx == 0 else 1)
            for line in lines:
                doc.add_paragraph(str(line))
        doc.save(str(target_path))
