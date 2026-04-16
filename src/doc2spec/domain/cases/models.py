from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, Field


class CaseStatus(StrEnum):
    """케이스 처리 상태."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class OrganizationKey(BaseModel):
    """정책 조회용 조직 키."""

    company: str
    department: str
    team: str


class CaseRecord(BaseModel):
    """문서 묶음 처리 케이스."""

    case_id: str = Field(default_factory=lambda: str(uuid4()))
    organization: OrganizationKey
    file_names: list[str]
    policy_version: str
    model_version: str
    status: CaseStatus = CaseStatus.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AcceptedTask(BaseModel):
    """접수 직후 예약된 작업 정보."""

    queue_name: str
    task_name: str


class CaseSubmissionResponse(BaseModel):
    """케이스 접수 응답."""

    case_id: str
    status: CaseStatus
    policy_version: str
    model_version: str
    accepted_tasks: list[AcceptedTask]

