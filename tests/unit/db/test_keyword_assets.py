from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from doc2spec.infra.db.keyword_assets import (
    export_keyword_workbook,
    load_fupsheet_prompt_bundle,
    load_keyword_workbook,
    load_rotating_prompt_bundle,
)


def test_fupsheet_prompt_bundle_can_be_parsed() -> None:
    prompt_templates, keyword_fields = load_fupsheet_prompt_bundle(
        "/home/a524405/doc2spec/sample_data/고차/fupsheet_prompt.json"
    )

    assert len(prompt_templates) >= 6
    assert any(prompt.subject == "switchgeartype_prompt" for prompt in prompt_templates)
    assert len(keyword_fields) >= 20
    assert keyword_fields[0].serial_number.startswith("A-")
    assert keyword_fields[0].field_code.startswith("A_")


def test_keyword_workbook_is_exported_with_expected_sheets(tmp_path: Path) -> None:
    prompt_templates, keyword_fields = load_fupsheet_prompt_bundle(
        "/home/a524405/doc2spec/sample_data/고차/fupsheet_prompt.json"
    )
    workbook_path = export_keyword_workbook(
        str(tmp_path / "hcb_keyword_template.xlsx"),
        prompt_templates,
        keyword_fields,
        company_name="HD현대일렉트릭",
        department_name="전력기기 고압차단기설계",
        team_name="고압차단기설계팀",
        classification_code="SWITCHGEAR_TYPE",
        source_prompt_text_path="/home/a524405/doc2spec/sample_data/고차/fupsheet_prompt_260525.txt",
    )

    workbook = load_workbook(workbook_path)

    assert "작성가이드" in workbook.sheetnames
    assert "팀프롬프트" in workbook.sheetnames
    assert "분류스키마" in workbook.sheetnames
    assert "키워드정의" in workbook.sheetnames
    assert workbook["키워드정의"].max_row > 10
    assert [cell.value for cell in workbook["분류스키마"][1][:5]] == [
        "company_name",
        "department_name",
        "team_name",
        "class_type_name",
        "class_type_code",
    ]
    assert [cell.value for cell in workbook["키워드정의"][1][3:12]] == [
        "class_type_code",
        "class_type_value_code",
        "class_type_value_name",
        "prompt_group",
        "serial_number",
        "spec_code",
        "category",
        "spec_name",
        "spec_description",
    ]


def test_exported_workbook_can_be_loaded_back() -> None:
    prompt_templates, keyword_fields = load_fupsheet_prompt_bundle(
        "/home/a524405/doc2spec/sample_data/고차/fupsheet_prompt.json"
    )
    bundle = load_keyword_workbook("/home/a524405/doc2spec/sample_data/고차/hcb_keyword_input_template.xlsx")

    assert bundle.company_name == "HD현대일렉트릭"
    assert bundle.department_name == "전력기기 고압차단기설계"
    assert bundle.team_name == "고압차단기설계팀"
    assert bundle.classification_schema.classification_code == "SWITCHGEAR_TYPE"
    assert len(bundle.prompt_templates) == len([prompt for prompt in prompt_templates if not prompt.subject.startswith("description_prompt_")])
    assert len(bundle.keyword_fields) >= len(keyword_fields)


def test_rotating_prompt_bundle_can_be_parsed() -> None:
    prompt_templates, keyword_fields = load_rotating_prompt_bundle(
        "/home/a524405/doc2spec/sample_data/회전"
    )

    assert any(prompt.stage == "classification_system" for prompt in prompt_templates)
    assert any(prompt.stage == "detail_instruction" and prompt.group_code == "GENERATOR" for prompt in prompt_templates)
    assert any(field.classification_value_code == "GENERATOR" for field in keyword_fields)
    assert any(field.classification_value_code == "MOTOR" for field in keyword_fields)
    assert len(keyword_fields) > 50


def test_load_keyword_workbook_accepts_instruction2_canonical_headers() -> None:
    workbook = load_workbook("/home/a524405/doc2spec/sample_data/고차/hcb_keyword_input_template.xlsx")
    schema_sheet = workbook["분류스키마"]
    keyword_sheet = workbook["키워드정의"]

    schema_headers = [cell.value for cell in schema_sheet[1]]
    keyword_headers = [cell.value for cell in keyword_sheet[1]]

    schema_renames = {
        "classification_name": "class_type_name",
        "classification_code": "class_type_code",
    }
    keyword_renames = {
        "classification_code": "class_type_code",
        "classification_value_code": "class_type_value_code",
        "classification_value_name": "class_type_value_name",
        "field_code": "spec_code",
        "category_name": "category",
        "field_name": "spec_name",
        "description": "spec_description",
        "definition": "spec_definition",
    }

    for index, value in enumerate(schema_headers, start=1):
        if value in schema_renames:
            schema_sheet.cell(row=1, column=index).value = schema_renames[value]
    for index, value in enumerate(keyword_headers, start=1):
        if value in keyword_renames:
            keyword_sheet.cell(row=1, column=index).value = keyword_renames[value]

    buffer = BytesIO()
    workbook.save(buffer)
    bundle = load_keyword_workbook(buffer.getvalue())

    assert bundle.classification_schema.class_type_code == "SWITCHGEAR_TYPE"
    assert bundle.keyword_fields[0].spec_code
    assert bundle.keyword_fields[0].spec_name
