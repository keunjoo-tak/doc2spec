from pathlib import Path

from fastapi.testclient import TestClient

from doc2spec.api.app import create_app


def test_openapi_marks_multipart_files_as_binary_uploads() -> None:
    client = TestClient(create_app())

    openapi = client.get("/openapi.json").json()
    cases_schema_ref = openapi["paths"]["/api/v1/cases"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]["schema"]["$ref"]
    extraction_schema_ref = openapi["paths"]["/api/v1/extractions/run"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]["schema"]["$ref"]

    cases_schema = openapi["components"]["schemas"][cases_schema_ref.split("/")[-1]]
    extraction_schema = openapi["components"]["schemas"][extraction_schema_ref.split("/")[-1]]
    rules_schema_ref = openapi["paths"]["/api/v1/rules/import"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]["schema"]["$ref"]
    rules_schema = openapi["components"]["schemas"][rules_schema_ref.split("/")[-1]]
    docling_schema_ref = openapi["paths"]["/api/v1/model-runtime/docling/convert-markdown"]["post"][
        "requestBody"
    ]["content"]["multipart/form-data"]["schema"]["$ref"]
    docling_schema = openapi["components"]["schemas"][docling_schema_ref.split("/")[-1]]
    docling_json_schema_ref = openapi["paths"]["/api/v1/model-runtime/docling/convert-lossless-json"]["post"][
        "requestBody"
    ]["content"]["multipart/form-data"]["schema"]["$ref"]
    docling_json_schema = openapi["components"]["schemas"][docling_json_schema_ref.split("/")[-1]]
    glm_schema_ref = openapi["paths"]["/api/v1/model-runtime/glm-ocr/recognize"]["post"]["requestBody"][
        "content"
    ]["multipart/form-data"]["schema"]["$ref"]
    glm_schema = openapi["components"]["schemas"][glm_schema_ref.split("/")[-1]]

    assert cases_schema["properties"]["files"]["type"] == "array"
    assert cases_schema["properties"]["files"]["items"] == {"type": "string", "format": "binary"}
    assert extraction_schema["properties"]["files"]["type"] == "array"
    assert extraction_schema["properties"]["files"]["items"] == {"type": "string", "format": "binary"}
    assert rules_schema["properties"]["workbook"]["type"] == "string"
    assert rules_schema["properties"]["workbook"]["format"] == "binary"
    assert rules_schema["properties"]["workbook"]["description"] == "현업이 작성한 규칙 정의 엑셀(.xlsx)"
    assert docling_schema["properties"]["file"]["type"] == "string"
    assert docling_schema["properties"]["file"]["format"] == "binary"
    assert docling_json_schema["properties"]["file"]["type"] == "string"
    assert docling_json_schema["properties"]["file"]["format"] == "binary"
    assert glm_schema["properties"]["image"]["type"] == "string"
    assert glm_schema["properties"]["image"]["format"] == "binary"


def test_health_check_returns_ok() -> None:
    client = TestClient(create_app())

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_app_creates_output_log_file() -> None:
    create_app()

    assert Path("/home/a524405/doc2spec/output.log").exists()


def test_submit_case_accepts_files_and_organization_key() -> None:
    client = TestClient(create_app())

    response = client.post(
        "/api/v1/cases",
        data={
            "company": "HD현대일렉트릭",
            "department": "전력기기 고압차단기설계",
            "team": "고압차단기설계팀",
        },
        files=[("files", ("spec.pdf", b"dummy content", "application/pdf"))],
    )

    assert response.status_code == 202
    payload = response.json()
    assert payload["status"] == "pending"
    assert payload["policy_version"]
    assert payload["model_version"] == "qwen3"
    assert len(payload["accepted_tasks"]) == 2


def test_rule_import_accepts_excel_workbook() -> None:
    client = TestClient(create_app())
    workbook_path = "/home/a524405/doc2spec/sample_data/고차/hcb_keyword_input_template.xlsx"

    with open(workbook_path, "rb") as workbook:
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
                    ("hcb_keyword_input_template.xlsx", workbook.read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                )
            ],
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["company_code"] == "HDE"
    assert payload["dept_code"] == "C"
    assert payload["team_code"] == "C01"
    assert payload["classification_code"] == "SWITCHGEAR_TYPE"
    assert payload["class_type_code"] == "SWITCHGEAR_TYPE"
    assert payload["imported_prompt_templates"] >= 4
    assert payload["imported_fields"] >= 100
    assert payload["imported_spec_definitions"] >= 100
