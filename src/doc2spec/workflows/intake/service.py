import logging

from fastapi import UploadFile

from doc2spec.domain.cases.models import (
    CaseRecord,
    CaseSubmissionResponse,
)
from doc2spec.infra.db.repositories import CaseRepository, OrganizationRepository, RuleRepository
from doc2spec.workflows.extraction.service import ExtractionOrchestrator


class CaseSubmissionService:
    """문서 묶음 접수와 초기 예약을 담당한다."""

    def __init__(
        self,
        organization_repository: OrganizationRepository,
        rule_repository: RuleRepository,
        case_repository: CaseRepository,
        orchestrator: ExtractionOrchestrator,
    ) -> None:
        self._organization_repository = organization_repository
        self._rule_repository = rule_repository
        self._case_repository = case_repository
        self._orchestrator = orchestrator

        self._logger = logging.getLogger(__name__)

    async def submit_case(
        self,
        files: list[UploadFile],
        company: str,
        department: str,
        team: str,
    ) -> CaseSubmissionResponse:
        self._logger.info(
            "case submission started company=%s department=%s team=%s file_count=%s",
            company,
            department,
            team,
            len(files),
        )
        organization = self._organization_repository.resolve(
            company=company,
            department=department,
            team=team,
        )
        self._logger.info(
            "organization resolved company_code=%s dept_code=%s team_code=%s",
            organization.company_code,
            organization.dept_code,
            organization.team_code,
        )
        rule_bundle = self._rule_repository.get_rule_bundle(
            company=company, department=department, team=team
        )
        self._logger.info(
            "rule bundle loaded team_code=%s classification_schema_count=%s field_rule_count=%s prompt_template_count=%s version=%s",
            organization.team_code,
            len(rule_bundle.classification_schemas),
            len(rule_bundle.field_rules),
            len(rule_bundle.prompt_templates),
            rule_bundle.version,
        )
        case_record = self._case_repository.create_case(
            organization=organization,
            file_names=[file.filename or "unnamed" for file in files],
            policy_version=rule_bundle.version,
            model_version="qwen3",
        )
        self._logger.info(
            "case record created case_id=%s status=%s file_names=%s",
            case_record.case_id,
            case_record.status,
            [file.filename or "unnamed" for file in files],
        )
        accepted_tasks = self._orchestrator.plan_initial_tasks(case_record=case_record)
        self._logger.info(
            "initial tasks planned case_id=%s task_count=%s tasks=%s",
            case_record.case_id,
            len(accepted_tasks),
            accepted_tasks,
        )
        return CaseSubmissionResponse(
            case_id=case_record.case_id,
            status=case_record.status,
            policy_version=case_record.policy_version,
            model_version=case_record.model_version,
            accepted_tasks=accepted_tasks,
        )
