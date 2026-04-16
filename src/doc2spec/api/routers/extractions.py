import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile

from doc2spec.config.dependencies import get_extraction_execution_service
from doc2spec.domain.extraction.models import ExtractionExecutionResponse
from doc2spec.workflows.extraction.execution_service import ExtractionExecutionService

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/api/v1/extractions/run",
    response_model=ExtractionExecutionResponse,
    tags=["extractions"],
)
async def run_extraction(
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
    service: ExtractionExecutionService = Depends(get_extraction_execution_service),
) -> ExtractionExecutionResponse:
    """규칙 DB와 LLM을 사용해 동기 추출을 실행한다."""
    logger.info(
        "run_extraction requested company=%s department=%s team=%s file_count=%s",
        company,
        department,
        team,
        len(files),
    )
    return await service.execute(
        files=files,
        company=company,
        department=department,
        team=team,
    )
