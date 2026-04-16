from __future__ import annotations

import logging

from fastapi import UploadFile

from doc2spec.domain.rules.models import RuleImportResponse
from doc2spec.infra.db.keyword_assets import load_keyword_workbook
from doc2spec.infra.db.repositories import OrganizationRepository, RuleRepository


class RuleImportService:
    """현업 엑셀 워크북을 읽어 조직별 규칙 DB에 반영한다."""

    def __init__(
        self,
        organization_repository: OrganizationRepository,
        rule_repository: RuleRepository,
    ) -> None:
        self._organization_repository = organization_repository
        self._rule_repository = rule_repository
        self._logger = logging.getLogger(__name__)

    async def import_workbook(
        self,
        *,
        workbook: UploadFile,
        company: str,
        department: str,
        team: str,
        replace_existing: bool = False,
    ) -> RuleImportResponse:
        self._logger.info(
            "rule import started company=%s department=%s team=%s replace_existing=%s workbook=%s",
            company,
            department,
            team,
            replace_existing,
            workbook.filename,
        )
        organization = self._organization_repository.resolve(company=company, department=department, team=team)
        content = await workbook.read()
        self._logger.info("rule import workbook read bytes=%s", len(content))
        bundle = load_keyword_workbook(content)
        self._logger.info(
            "rule import workbook parsed class_type_code=%s prompt_template_count=%s spec_definition_count=%s",
            bundle.classification_schema.class_type_code,
            len(bundle.prompt_templates),
            len(bundle.keyword_fields),
        )
        rule_bundle = self._rule_repository.import_keyword_workbook(
            company=company,
            department=department,
            team=team,
            bundle=bundle,
            replace_existing=replace_existing,
        )
        self._logger.info(
            "rule import completed team_code=%s policy_version=%s imported_prompt_templates=%s imported_spec_definitions=%s",
            organization.team_code,
            rule_bundle.version,
            len(bundle.prompt_templates),
            len(bundle.keyword_fields),
        )
        return RuleImportResponse(
            company_code=organization.company_code,
            dept_code=organization.dept_code,
            team_code=organization.team_code,
            classification_code=bundle.classification_schema.classification_code,
            class_type_code=bundle.classification_schema.class_type_code,
            imported_prompt_templates=len(bundle.prompt_templates),
            imported_fields=len(bundle.keyword_fields),
            imported_spec_definitions=len(bundle.keyword_fields),
            replace_existing=replace_existing,
            policy_version=rule_bundle.version,
        )
