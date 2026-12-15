"""Project, analysis history, and background task schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ProjectCreateRequest(BaseModel):
    """Create a new isolated MediaGuard project."""

    name: str = Field(min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=2000)


class ProjectResponse(BaseModel):
    """Basic project representation."""

    id: str
    name: str
    description: str | None = None
    owner_id: str
    status: str
    created_at: datetime
    updated_at: datetime


class ProjectSummaryResponse(ProjectResponse):
    """Project list item including clearance status and audience summary (FR-M6-01)."""

    media_count: int = 0
    contract_count: int = 0
    open_flags_count: int = 0
    clearance_status: str = "Pending review"
    audience_summary: dict[str, Any] | None = None


class ProjectHistoryResponse(BaseModel):
    """Complete analysis history for a project (FR-M6-10)."""

    project_id: str
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    verifications: list[dict[str, Any]] = Field(default_factory=list)
    audience_insights: list[dict[str, Any]] = Field(default_factory=list)
    reports: list[dict[str, Any]] = Field(default_factory=list)


class TaskStatusResponse(BaseModel):
    """Async background task status response (NFR-P-04)."""

    id: str
    project_id: str
    task_type: str
    status: str
    progress: int
    status_message: str | None = None
    result_payload: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
