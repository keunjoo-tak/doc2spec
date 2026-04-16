import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import UploadFile

from doc2spec.domain.extraction.models import ExtractionExecutionResponse
from doc2spec.infra.db.repositories import CaseRepository, OrganizationRepository, ResultRepository, RuleRepository
from doc2spec.workflows.extraction.runtime import ExtractionRuntime


class ExtractionExecutionService:
    """동기 추출 실행 서비스."""

    def __init__(
        self,
        organization_repository: OrganizationRepository,
        rule_repository: RuleRepository,
        case_repository: CaseRepository,
        result_repository: ResultRepository,
        extraction_runtime: ExtractionRuntime,
    ) -> None:
        self._organization_repository = organization_repository
        self._rule_repository = rule_repository
        self._case_repository = case_repository
        self._result_repository = result_repository
        self._extraction_runtime = extraction_runtime
        self._logger = logging.getLogger(__name__)

    async def execute(
        self,
        files: list[UploadFile],
        company: str,
        department: str,
        team: str,
    ) -> ExtractionExecutionResponse:
        self._logger.info(
            "extraction execution started company=%s department=%s team=%s file_count=%s",
            company,
            department,
            team,
            len(files),
        )
        organization = self._organization_repository.resolve(company, department, team)
        rule_bundle = self._rule_repository.get_rule_bundle(company, department, team)
        file_names = [file.filename or "unnamed" for file in files]
        self._logger.info(
            "extraction organization resolved company_code=%s dept_code=%s team_code=%s field_rule_count=%s prompt_template_count=%s",
            organization.company_code,
            organization.dept_code,
            organization.team_code,
            len(rule_bundle.field_rules),
            len(rule_bundle.prompt_templates),
        )
        case_record = self._case_repository.create_case(
            organization=organization,
            file_names=file_names,
            policy_version=rule_bundle.version,
            model_version="qwen3",
            status="processing",
        )
        self._logger.info(
            "extraction case created case_id=%s policy_version=%s files=%s",
            case_record.case_id,
            rule_bundle.version,
            file_names,
        )
        try:
            with TemporaryDirectory(prefix="doc2spec_case_") as temp_dir:
                file_paths = []
                for upload in files:
                    target = Path(temp_dir) / (upload.filename or "unnamed")
                    content = await upload.read()
                    target.write_bytes(content)
                    file_paths.append(str(target))
                    self._logger.info(
                        "extraction temp file saved case_id=%s file=%s bytes=%s",
                        case_record.case_id,
                        target.name,
                        len(content),
                    )
                result = self._extraction_runtime.run_for_files(file_paths=file_paths, rule_bundle=rule_bundle)
            self._logger.info(
                "extraction runtime completed case_id=%s type_identification_count=%s extracted_spec_count=%s method=%s",
                case_record.case_id,
                len(result.type_identifications),
                len(result.extracted_specs),
                result.extraction_method,
            )
            self._result_repository.replace_results(
                case_id=case_record.case_id,
                company_code=organization.company_code,
                dept_code=organization.dept_code,
                team_code=organization.team_code,
                type_identifications=result.type_identifications,
                specs=result.extracted_specs,
            )
            self._logger.info(
                "extraction results persisted case_id=%s type_identification_count=%s extracted_spec_count=%s",
                case_record.case_id,
                len(result.type_identifications),
                len(result.extracted_specs),
            )
            self._case_repository.update_status(case_record.case_id, "completed")
            self._logger.info("extraction case completed case_id=%s", case_record.case_id)
        except Exception:
            self._case_repository.update_status(case_record.case_id, "failed")
            self._logger.exception("extraction execution failed case_id=%s", case_record.case_id)
            raise
        return ExtractionExecutionResponse(
            case_id=case_record.case_id,
            company_code=organization.company_code,
            dept_code=organization.dept_code,
            team_code=organization.team_code,
            type_identifications=result.type_identifications,
            extracted_specs=result.extracted_specs,
            extraction_method=result.extraction_method,
        )
