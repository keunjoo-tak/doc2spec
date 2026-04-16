import asyncio
import re
from io import BytesIO
from pathlib import Path

from starlette.datastructures import UploadFile

from doc2spec.config.dependencies import get_document_bundle_parser, get_prompt_loader
from doc2spec.infra.db.base import create_session_factory
from doc2spec.infra.db.bootstrap import bootstrap_database
from doc2spec.infra.db.models import (
    CaseDocumentModel,
    ExtractionCaseModel,
    ProjectExtractionResultModel,
    SpecExtractionResultModel,
    TypeIdentificationResultModel,
)
from doc2spec.infra.db.repositories import CaseRepository, OrganizationRepository, ResultRepository, RuleRepository
from doc2spec.workflows.extraction.db_driven_extractor import DbDrivenExtractionEngine
from doc2spec.workflows.extraction.db_prompt_builder import DbPromptBuilder
from doc2spec.workflows.extraction.execution_service import ExtractionExecutionService
from doc2spec.workflows.extraction.runtime import ExtractionRuntime


class _BaseFakeQwenClient:
    def estimate_tokens(self, text: str) -> int:
        return max(1, len(text.split()))

    def estimate_message_tokens(self, messages: list[dict[str, str]]) -> int:
        combined = "\n".join(message.get("content", "") for message in messages)
        return self.estimate_tokens(combined)

    def _extract_first_item(self, user_prompt: str) -> tuple[str, str] | None:
        lines = [line.strip() for line in user_prompt.splitlines()]
        for index, line in enumerate(lines):
            if not line.startswith("# "):
                continue
            serial = line[2:].strip()
            if not re.fullmatch(r"[A-Z0-9_-]+", serial):
                continue
            if serial in {"AI", "GIVEN", "BATCH"}:
                continue
            if index + 2 >= len(lines):
                continue
            field_name = lines[index + 2][2:].strip() if lines[index + 2].startswith("# ") else serial
            return serial, field_name
        return None


class _FakeHcbQwenClient(_BaseFakeQwenClient):
    def generate_validated_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict,
        response_model,
        max_new_tokens: int = 1024,
        max_retries: int = 2,
    ):
        if "분류 스키마" in user_prompt:
            return response_model.model_validate(
                {
                    "Results": [
                        {
                            "ClassType": "SWITCHGEAR_TYPE",
                            "ClassTypeValue": "145kV GIS",
                            "TypeComponents": [],
                            "Evidence": [
                                {
                                    "DocTitle": "05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf",
                                    "PageNum": "1",
                                    "Snippets": "145 kV gas-insulated switchgear",
                                }
                            ],
                        }
                    ]
                }
            )
        item = self._extract_first_item(user_prompt)
        if item is None:
            return response_model.model_validate({"Results": []})
        serial, field_name = item
        return response_model.model_validate(
            {
                "Results": [
                    {
                        "ClassTypeValue": "145kV GIS",
                        "Category": "General Requirements",
                        "SpecCode": serial.replace("-", "_").upper(),
                        "SpecName": field_name,
                        "SpecValue": "TEST_VALUE",
                        "Unit": "",
                        "Evidence": [
                            {
                                "DocTitle": "05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf",
                                "PageNum": "1",
                                "Snippets": f"evidence for {serial}",
                            }
                        ],
                        "Status": "Found",
                    }
                ]
            }
        )


class _FakeRotatingQwenClient(_BaseFakeQwenClient):
    def generate_validated_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict,
        response_model,
        max_new_tokens: int = 1024,
        max_retries: int = 2,
    ):
        if "분류 스키마" in user_prompt:
            return response_model.model_validate(
                {
                    "Results": [
                        {
                            "ClassType": "EQUIPMENT_TYPE",
                            "ClassTypeValue": "발전기",
                            "TypeComponents": [],
                            "Evidence": [
                                {
                                    "DocTitle": "HIMSEN_ispec_test.pdf",
                                    "PageNum": "1",
                                    "Snippets": "generator rated output 500 kW, 440 V",
                                }
                            ],
                        }
                    ]
                }
            )
        item = self._extract_first_item(user_prompt)
        if item is None:
            return response_model.model_validate({"Results": []})
        serial, field_name = item
        return response_model.model_validate(
            {
                "Results": [
                    {
                        "ClassTypeValue": "발전기",
                        "Category": "General",
                        "SpecCode": serial.replace("-", "_").upper(),
                        "SpecName": field_name,
                        "SpecValue": "ROTATING_TEST",
                        "Unit": "",
                        "Evidence": [
                            {
                                "DocTitle": "HIMSEN_ispec_test.pdf",
                                "PageNum": "1",
                                "Snippets": f"evidence for {serial}",
                            }
                        ],
                        "Status": "Found",
                    }
                ]
            }
        )


def _make_upload_file(path: Path) -> UploadFile:
    return UploadFile(file=BytesIO(path.read_bytes()), filename=path.name)


def _build_service(database_url: str, fake_qwen_client) -> ExtractionExecutionService:
    session_factory = create_session_factory(database_url)
    bootstrap_database(session_factory)
    session = session_factory()
    runtime = ExtractionRuntime(
        document_parser=get_document_bundle_parser(),
        prompt_loader=get_prompt_loader(),
        extraction_engine=DbDrivenExtractionEngine(
            qwen_client=fake_qwen_client,  # type: ignore[arg-type]
            prompt_builder=DbPromptBuilder(),
        ),
    )
    return ExtractionExecutionService(
        organization_repository=OrganizationRepository(session),
        rule_repository=RuleRepository(session),
        case_repository=CaseRepository(session),
        result_repository=ResultRepository(session),
        extraction_runtime=runtime,
    )


def test_hcb_sample_execution_persists_results_to_db(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'hcb_integration.sqlite3'}"
    service = _build_service(database_url, _FakeHcbQwenClient())
    sample_dir = Path("/home/a524405/doc2spec/sample_data/고차")
    files = [
        _make_upload_file(sample_dir / "05 - Vedlegg A Arbeidsbeskrivelse (1).pdf"),
        _make_upload_file(sample_dir / "05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf"),
    ]

    response = asyncio.run(
        service.execute(
            files=files,
            company="HD현대일렉트릭",
            department="전력기기 고압차단기설계",
            team="고압차단기설계팀",
        )
    )

    session_factory = create_session_factory(database_url)
    with session_factory() as session:
        case_row = session.get(ExtractionCaseModel, response.case_id)
        document_rows = session.query(CaseDocumentModel).filter_by(case_id=response.case_id).all()
        type_rows = session.query(TypeIdentificationResultModel).filter_by(case_id=response.case_id).all()
        spec_rows = session.query(SpecExtractionResultModel).filter_by(case_id=response.case_id).all()
        legacy_rows = session.query(ProjectExtractionResultModel).filter_by(project_id=response.case_id).all()

    assert response.company_code == "HDE"
    assert response.dept_code == "C"
    assert response.team_code == "C01"
    assert case_row is not None
    assert case_row.status == "completed"
    assert len(document_rows) == 2
    assert len(type_rows) == 1
    assert len(spec_rows) >= 1
    assert all(row.dept_code == "C" for row in spec_rows)
    assert any(row.class_type_code == "SWITCHGEAR_TYPE" for row in type_rows)
    assert any(row.class_type_value_code == "HV_GIS_145KV" for row in spec_rows)
    assert len(legacy_rows) >= 1


def test_rotating_sample_execution_persists_results_to_db(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'rotating_integration.sqlite3'}"
    service = _build_service(database_url, _FakeRotatingQwenClient())
    sample_pdf = Path("/home/a524405/doc2spec/sample_data/회전/HIMSEN_ispec_test.pdf")
    files = [_make_upload_file(sample_pdf)]

    response = asyncio.run(
        service.execute(
            files=files,
            company="HD현대일렉트릭",
            department="전력기기 회전기설계",
            team="회전기설계1팀",
        )
    )

    session_factory = create_session_factory(database_url)
    with session_factory() as session:
        case_row = session.get(ExtractionCaseModel, response.case_id)
        document_rows = session.query(CaseDocumentModel).filter_by(case_id=response.case_id).all()
        type_rows = session.query(TypeIdentificationResultModel).filter_by(case_id=response.case_id).all()
        spec_rows = session.query(SpecExtractionResultModel).filter_by(case_id=response.case_id).all()
        legacy_rows = session.query(ProjectExtractionResultModel).filter_by(project_id=response.case_id).all()

    assert response.company_code == "HDE"
    assert response.dept_code == "B"
    assert response.team_code == "B01"
    assert case_row is not None
    assert case_row.status == "completed"
    assert len(document_rows) == 1
    assert len(type_rows) == 1
    assert len(spec_rows) >= 1
    assert all(row.dept_code == "B" for row in spec_rows)
    assert any(row.class_type_code == "EQUIPMENT_TYPE" for row in type_rows)
    assert any(row.class_type_value_code == "GENERATOR" for row in spec_rows)
    assert len(legacy_rows) >= 1
