import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile

from doc2spec.config.dependencies import get_rule_import_service
from doc2spec.domain.rules.models import RuleImportResponse
from doc2spec.workflows.rules.import_service import RuleImportService

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/api/v1/rules/import",
    response_model=RuleImportResponse,
    tags=["rules"],
)
async def import_rule_workbook(
    workbook: Annotated[
        UploadFile,
        File(
            ...,
            description="현업이 작성한 규칙 정의 엑셀(.xlsx)",
        ),
    ],
    company: Annotated[str, Form(..., description="회사명")],
    department: Annotated[str, Form(..., description="부서명")],
    team: Annotated[str, Form(..., description="팀명")],
    replace_existing: Annotated[
        bool,
        Form(description="기존 조직 프롬프트/필드 규칙을 비활성화 후 재적재할지 여부"),
    ] = False,
    service: RuleImportService = Depends(get_rule_import_service),
) -> RuleImportResponse:
    """현업 키워드 정의 엑셀을 DB에 반영한다."""
    logger.info(
        "import_rule_workbook requested company=%s department=%s team=%s replace_existing=%s workbook=%s",
        company,
        department,
        team,
        replace_existing,
        workbook.filename,
    )
    return await service.import_workbook(
        workbook=workbook,
        company=company,
        department=department,
        team=team,
        replace_existing=replace_existing,
    )
