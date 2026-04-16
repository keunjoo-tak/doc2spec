import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile, status

from doc2spec.config.dependencies import get_case_submission_service
from doc2spec.domain.cases.models import CaseSubmissionResponse
from doc2spec.workflows.intake.service import CaseSubmissionService

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """프로세스 생존 여부를 반환한다."""
    return {"status": "ok"}


@router.post(
    "/api/v1/cases",
    response_model=CaseSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["cases"],
)
async def submit_case(
    files: Annotated[
        list[UploadFile],
        File(
            ...,
            description="업로드할 설계 문서 파일 목록",
        ),
    ],
    company: Annotated[str, Form(..., description="회사명")],
    department: Annotated[str, Form(..., description="부서명")],
    team: Annotated[str, Form(..., description="팀명")],
    service: CaseSubmissionService = Depends(get_case_submission_service),
) -> CaseSubmissionResponse:
    """문서 묶음 추출 케이스를 접수한다."""
    logger.info(
        "submit_case requested company=%s department=%s team=%s file_count=%s",
        company,
        department,
        team,
        len(files),
    )
    return await service.submit_case(
        files=files,
        company=company,
        department=department,
        team=team,
    )
