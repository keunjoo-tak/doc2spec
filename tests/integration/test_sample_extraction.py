from pathlib import Path

from doc2spec.config.dependencies import get_document_bundle_parser, get_prompt_loader
from doc2spec.infra.db.base import create_session_factory
from doc2spec.infra.db.bootstrap import bootstrap_database
from doc2spec.infra.db.repositories import RuleRepository
from doc2spec.workflows.extraction.db_driven_extractor import DbDrivenExtractionEngine
from doc2spec.workflows.extraction.db_prompt_builder import DbPromptBuilder
from doc2spec.workflows.extraction.runtime import ExtractionRuntime


class _FakeQwenClient:
    def estimate_tokens(self, text: str) -> int:
        return max(1, len(text.split()))

    def estimate_message_tokens(self, messages: list[dict[str, str]]) -> int:
        combined = "\n".join(message.get("content", "") for message in messages)
        return self.estimate_tokens(combined)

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
        if "ClassTypeValue" in user_prompt and "분류 스키마" in user_prompt:
            return response_model.model_validate(
                {
                    "Results": [
                        {
                            "ClassType": "SWITCHGEAR_TYPE",
                            "ClassTypeValue": "145 kV GIS",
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
        if 'PromptGroup = "A_H"' not in user_prompt:
            return response_model.model_validate({"Results": []})
        return response_model.model_validate(
            {
                "Results": [
                    {
                        "ClassTypeValue": "145 kV GIS",
                        "Category": "General Requirements",
                        "SpecCode": "A_1",
                        "SpecName": "Applicable International Standards",
                        "SpecValue": "IEC",
                        "Unit": "",
                        "Evidence": [
                            {
                                "DocTitle": "05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf",
                                "PageNum": "1",
                                "Snippets": "The switchgear shall comply with IEC standards.",
                            }
                        ],
                        "Status": "Found",
                    }
                ]
            }
        )


def test_sample_documents_can_be_parsed_and_switchgear_type_is_detected() -> None:
    runtime = ExtractionRuntime(
        document_parser=get_document_bundle_parser(),
        prompt_loader=get_prompt_loader(),
        extraction_engine=DbDrivenExtractionEngine(
            qwen_client=_FakeQwenClient(),  # type: ignore[arg-type]
            prompt_builder=DbPromptBuilder(),
        ),
    )
    session_factory = create_session_factory("sqlite+pysqlite:////tmp/doc2spec_test.sqlite3")
    bootstrap_database(session_factory)
    with session_factory() as session:
        rule_bundle = RuleRepository(session).get_rule_bundle(
            company="HD현대일렉트릭",
            department="전력기기 고압차단기설계",
            team="고압차단기설계팀",
        )
    sample_dir = Path("/home/a524405/doc2spec/sample_data/고차")
    file_paths = sorted(str(path) for path in sample_dir.glob("*.pdf"))

    result = runtime.run_for_files(file_paths, rule_bundle=rule_bundle)

    assert len(result.parsed_documents) == 2
    assert result.type_identifications
    assert result.type_identifications[0].class_type_value == "145 kV GIS"
    assert result.extracted_specs[0].spec_code == "A_1"
    assert result.extraction_method == "db_qwen3"
    assert result.prompt_context.startswith("team_db_prompts[C01]")
