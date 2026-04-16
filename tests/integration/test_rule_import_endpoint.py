from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from doc2spec.api.app import create_app
from doc2spec.config.dependencies import initialize_database, reset_dependency_caches
from doc2spec.infra.db.base import create_session_factory
from doc2spec.infra.db.models import (
    ClassificationSchemaModel,
    ClassificationValueModel,
    FieldDefinitionModel,
    FieldRuleModel,
    OrgUnitModel,
    PromptTemplateModel,
)


@pytest.fixture
def isolated_rule_import_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    database_url = f"sqlite+pysqlite:///{tmp_path / 'rule_import.sqlite3'}"
    monkeypatch.setenv("DOC2SPEC_DATABASE_URL", database_url)
    monkeypatch.setenv("DOC2SPEC_ENABLE_GLM_OCR_FALLBACK", "false")
    reset_dependency_caches()
    initialize_database()
    client = TestClient(create_app())
    try:
        yield client, database_url
    finally:
        reset_dependency_caches()


def _modified_workbook_bytes(
    workbook_path: str,
    *,
    prompt_suffix: str,
    field_suffix: str,
) -> tuple[bytes, str, str]:
    workbook = load_workbook(workbook_path)
    prompt_sheet = workbook["팀프롬프트"]
    keyword_sheet = workbook["키워드정의"]

    prompt_headers = [cell.value for cell in prompt_sheet[1]]
    keyword_headers = [cell.value for cell in keyword_sheet[1]]
    prompt_col = prompt_headers.index("prompt_text") + 1
    subject_col = prompt_headers.index("subject") + 1
    rule_col_name = "extraction_rule" if "extraction_rule" in keyword_headers else "spec_definition"
    rule_col = keyword_headers.index(rule_col_name) + 1
    field_code_col_name = "field_code" if "field_code" in keyword_headers else "spec_code"
    field_code_col = keyword_headers.index(field_code_col_name) + 1
    class_type_value_code_col_name = (
        "classification_value_code"
        if "classification_value_code" in keyword_headers
        else "class_type_value_code"
    )
    class_type_value_code_col = keyword_headers.index(class_type_value_code_col_name) + 1

    prompt_subject = str(prompt_sheet.cell(row=2, column=subject_col).value)
    prompt_sheet.cell(row=2, column=prompt_col).value = (
        f"{prompt_sheet.cell(row=2, column=prompt_col).value}\n\n{prompt_suffix}"
    )

    field_code = str(keyword_sheet.cell(row=2, column=field_code_col).value)
    class_type_value_code = keyword_sheet.cell(row=2, column=class_type_value_code_col).value
    keyword_sheet.cell(row=2, column=rule_col).value = (
        f"{keyword_sheet.cell(row=2, column=rule_col).value}\n{field_suffix}"
    )

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue(), prompt_subject, field_code, (
        str(class_type_value_code) if class_type_value_code not in (None, "") else None
    )


def test_rules_import_endpoint_updates_hcb_rule_assets_in_db(
    isolated_rule_import_client,
) -> None:
    client, database_url = isolated_rule_import_client
    workbook_bytes, prompt_subject, field_code, class_type_value_code = _modified_workbook_bytes(
        "/home/a524405/doc2spec/sample_data/고차/hcb_keyword_input_template.xlsx",
        prompt_suffix="INTEGRATION_HCB_PROMPT_MARKER",
        field_suffix="INTEGRATION_HCB_RULE_MARKER",
    )

    response = client.post(
        "/api/v1/rules/import",
        data={
            "company": "HD현대일렉트릭",
            "department": "전력기기 고압차단기설계",
            "team": "고압차단기설계팀",
            "replace_existing": "false",
        },
        files=[
            (
                "workbook",
                (
                    "hcb_keyword_input_template.xlsx",
                    workbook_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            )
        ],
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["class_type_code"] == "SWITCHGEAR_TYPE"
    assert payload["classification_code"] == "SWITCHGEAR_TYPE"
    assert payload["imported_spec_definitions"] >= 100

    session_factory = create_session_factory(database_url)
    with session_factory() as session:
        org = session.scalar(
            select(OrgUnitModel).where(
                OrgUnitModel.company_code == "HDE",
                OrgUnitModel.dept_code == "C",
                OrgUnitModel.team_code == "C01",
            )
        )
        assert org is not None

        prompt_row = session.scalar(
            select(PromptTemplateModel).where(
                PromptTemplateModel.org_unit_id == org.id,
                PromptTemplateModel.subject == prompt_subject,
                PromptTemplateModel.active_yn.is_(True),
            )
        )
        field_row = session.scalar(
            select(FieldDefinitionModel).where(
                FieldDefinitionModel.org_unit_id == org.id,
                FieldDefinitionModel.field_code == field_code,
                FieldDefinitionModel.active_yn.is_(True),
            )
        )
        schema_row = session.scalar(
            select(ClassificationSchemaModel).where(
                ClassificationSchemaModel.org_unit_id == org.id,
                ClassificationSchemaModel.classification_code == "SWITCHGEAR_TYPE",
            )
        )
        assert prompt_row is not None
        assert field_row is not None
        assert schema_row is not None
        classification_value_id = None
        if class_type_value_code is not None:
            value_row = session.scalar(
                select(ClassificationValueModel).where(
                    ClassificationValueModel.classification_schema_id == schema_row.id,
                    ClassificationValueModel.value_code == class_type_value_code,
                )
            )
            assert value_row is not None
            classification_value_id = value_row.id

        rule_row = session.scalar(
            select(FieldRuleModel).where(
                FieldRuleModel.field_id == field_row.id,
                FieldRuleModel.classification_schema_id == schema_row.id,
                FieldRuleModel.classification_value_id == classification_value_id,
                FieldRuleModel.active_yn.is_(True),
            )
        )

        assert rule_row is not None
        assert "INTEGRATION_HCB_PROMPT_MARKER" in prompt_row.prompt_text
        assert "INTEGRATION_HCB_RULE_MARKER" in rule_row.extraction_rule


def test_rules_import_endpoint_updates_rotating_rule_assets_in_db(
    isolated_rule_import_client,
) -> None:
    client, database_url = isolated_rule_import_client
    workbook_bytes, prompt_subject, field_code, class_type_value_code = _modified_workbook_bytes(
        "/home/a524405/doc2spec/sample_data/회전/rotating_keyword_input_template.xlsx",
        prompt_suffix="INTEGRATION_ROTATING_PROMPT_MARKER",
        field_suffix="INTEGRATION_ROTATING_RULE_MARKER",
    )

    response = client.post(
        "/api/v1/rules/import",
        data={
            "company": "HD현대일렉트릭",
            "department": "전력기기 회전기설계",
            "team": "회전기설계1팀",
            "replace_existing": "true",
        },
        files=[
            (
                "workbook",
                (
                    "rotating_keyword_input_template.xlsx",
                    workbook_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            )
        ],
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["class_type_code"] == "EQUIPMENT_TYPE"
    assert payload["classification_code"] == "EQUIPMENT_TYPE"
    assert payload["imported_spec_definitions"] > 50

    session_factory = create_session_factory(database_url)
    with session_factory() as session:
        org = session.scalar(
            select(OrgUnitModel).where(
                OrgUnitModel.company_code == "HDE",
                OrgUnitModel.dept_code == "B",
                OrgUnitModel.team_code == "B01",
            )
        )
        assert org is not None

        prompt_row = session.scalar(
            select(PromptTemplateModel).where(
                PromptTemplateModel.org_unit_id == org.id,
                PromptTemplateModel.subject == prompt_subject,
                PromptTemplateModel.active_yn.is_(True),
            )
        )
        field_row = session.scalar(
            select(FieldDefinitionModel).where(
                FieldDefinitionModel.org_unit_id == org.id,
                FieldDefinitionModel.field_code == field_code,
                FieldDefinitionModel.active_yn.is_(True),
            )
        )
        schema_row = session.scalar(
            select(ClassificationSchemaModel).where(
                ClassificationSchemaModel.org_unit_id == org.id,
                ClassificationSchemaModel.classification_code == "EQUIPMENT_TYPE",
            )
        )
        assert prompt_row is not None
        assert field_row is not None
        assert schema_row is not None
        classification_value_id = None
        if class_type_value_code is not None:
            value_row = session.scalar(
                select(ClassificationValueModel).where(
                    ClassificationValueModel.classification_schema_id == schema_row.id,
                    ClassificationValueModel.value_code == class_type_value_code,
                )
            )
            assert value_row is not None
            classification_value_id = value_row.id

        rule_row = session.scalar(
            select(FieldRuleModel).where(
                FieldRuleModel.field_id == field_row.id,
                FieldRuleModel.classification_schema_id == schema_row.id,
                FieldRuleModel.classification_value_id == classification_value_id,
                FieldRuleModel.active_yn.is_(True),
            )
        )

        assert rule_row is not None
        assert "INTEGRATION_ROTATING_PROMPT_MARKER" in prompt_row.prompt_text
        assert "INTEGRATION_ROTATING_RULE_MARKER" in rule_row.extraction_rule
