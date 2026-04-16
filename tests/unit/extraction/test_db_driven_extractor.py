import re
import threading
import time

from doc2spec.domain.extraction.models import ParsedDocument, TypeIdentificationItem
from doc2spec.domain.rules.models import (
    ClassificationSchemaSpec,
    ClassificationValueSpec,
    FieldRuleSpec,
    OrgUnitSpec,
    PromptTemplateSpec,
    RuleBundle,
)
from doc2spec.workflows.extraction.db_driven_extractor import DbDrivenExtractionEngine
from doc2spec.workflows.extraction.db_prompt_builder import DbPromptBuilder


class _FakeQwenClient:
    def __init__(self, field_names: dict[str, str]) -> None:
        self._field_names = field_names
        self.call_count = 0
        self.max_inflight = 0
        self._inflight = 0
        self._lock = threading.Lock()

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
        serials = re.findall(r"^#\s*([A-Z]-\d+)\s*$", user_prompt, re.MULTILINE)
        with self._lock:
            self.call_count += 1
            self._inflight += 1
            self.max_inflight = max(self.max_inflight, self._inflight)
        time.sleep(0.02)
        try:
            return response_model.model_validate(
                {
                    "Results": [
                    {
                        "ClassTypeValue": "145 kV GIS",
                        "Category": "General",
                        "SpecCode": serial,
                        "SpecName": self._field_names[serial],
                        "SpecValue": serial,
                        "Unit": "",
                        "Evidence": [
                            {
                                "DocTitle": "sample.pdf",
                                "PageNum": "1",
                                "Snippets": f"evidence for {serial}",
                            }
                        ],
                        "Status": "Found",
                    }
                    for serial in serials
                    if serial in self._field_names
                    ]
                }
            )
        finally:
            with self._lock:
                self._inflight -= 1


def test_extraction_batches_are_split_by_token_budget_and_parallelized() -> None:
    field_rules = []
    field_names: dict[str, str] = {}
    for index in range(1, 7):
        serial = f"A-{index}"
        field_name = f"Field {index}"
        field_names[serial] = field_name
        field_rules.append(
            FieldRuleSpec(
                field_id=index,
                field_code=f"A_{index}",
                field_name=field_name,
                description=f"description {index}",
                definition=f"definition {index}",
                output_format="STRING",
                required_yn=False,
                multi_product_yn=True,
                classification_schema_id=1,
                classification_code="SWITCHGEAR_TYPE",
                extraction_rule=" ".join(["logic"] * 40),
                priority_order=index,
                serial_number=serial,
                category_name="General",
                prompt_group=None,
                output_order=index,
            )
        )

    rule_bundle = RuleBundle(
        organization=OrgUnitSpec(
            company_code="HDE",
            company_name="HD현대일렉트릭",
            dept_code="C",
            dept_name="전력기기 고압차단기설계",
            team_code="C01",
            team_name="고압차단기설계팀",
        ),
        classification_schemas=[
            ClassificationSchemaSpec(
                classification_schema_id=1,
                classification_name="설계 대상 유형",
                classification_code="SWITCHGEAR_TYPE",
            )
        ],
        field_rules=field_rules,
        prompt_templates=[
            PromptTemplateSpec(
                subject="team_system",
                prompt_text="You are a team extraction engine.",
                prompt_type="system",
                stage="system",
            ),
            PromptTemplateSpec(
                subject="team_instruction",
                prompt_text="Extract values for {switchgear_type}.",
                prompt_type="user",
                stage="detail_instruction",
            ),
        ],
        version="test",
    )
    documents = [
        ParsedDocument(
            source_file="sample.pdf",
            lossless_json={
                "schema_name": "doc2spec.docling.lossless.v1",
                "pages": [{"page_no": 1}],
                "items": [{"item_type": "TextItem", "text": "Rated values and project requirements."}],
                "text_content": "Rated values and project requirements.",
            },
            text_content="Rated values and project requirements.",
            parse_method="docling_json",
        )
    ]
    fake_qwen = _FakeQwenClient(field_names=field_names)
    engine = DbDrivenExtractionEngine(
        qwen_client=fake_qwen,  # type: ignore[arg-type]
        prompt_builder=DbPromptBuilder(),
        max_parallel_calls=3,
        max_input_tokens=180,
        max_new_tokens=512,
    )

    extracted_specs, runtime_metrics = engine.extract(
        format_prompt_fallback='{"results": []}',
        rule_bundle=rule_bundle,
        documents=documents,
        type_identifications=[
            TypeIdentificationItem(
                ClassType="SWITCHGEAR_TYPE",
                ClassTypeValue="145 kV GIS",
                TypeComponents=[],
                Evidence=[{"DocTitle": "sample.pdf", "PageNum": "1", "Snippets": "145 kV GIS"}],
                classification_code="SWITCHGEAR_TYPE",
                classification_value_code="SWITCHGEAR_TYPE__145_KV_GIS",
                product_key="145_KV_GIS",
            )
        ],
    )

    assert len(runtime_metrics.extraction_batches) > 1
    assert len(extracted_specs) == len(field_rules)
    assert fake_qwen.call_count == len(runtime_metrics.extraction_batches)
    assert fake_qwen.max_inflight <= 3


def test_type_identification_result_is_resolved_to_db_codes() -> None:
    engine = DbDrivenExtractionEngine(
        qwen_client=_FakeQwenClient(field_names={}),  # type: ignore[arg-type]
        prompt_builder=DbPromptBuilder(),
    )
    rule_bundle = RuleBundle(
        organization=OrgUnitSpec(
            company_code="HDE",
            company_name="HD현대일렉트릭",
            dept_code="B",
            dept_name="전력기기 회전기설계",
            team_code="B01",
            team_name="회전기설계1팀",
        ),
        classification_schemas=[
            ClassificationSchemaSpec(
                classification_schema_id=1,
                classification_name="설비 유형",
                classification_code="EQUIPMENT_TYPE",
                values=[
                    ClassificationValueSpec(
                        value_code="GENERATOR",
                        value_name="발전기",
                    )
                ],
            )
        ],
        field_rules=[],
        prompt_templates=[],
        version="test",
    )

    resolved = engine._resolve_type_identifications(  # type: ignore[attr-defined]
        [
            TypeIdentificationItem(
                ClassType="EQUIPMENT_TYPE",
                ClassTypeValue="발전기",
                TypeComponents=[],
                Evidence=[{"DocTitle": "sample.pdf", "PageNum": "1", "Snippets": "발전기"}],
            )
        ],
        rule_bundle,
    )

    assert resolved[0].classification_code == "EQUIPMENT_TYPE"
    assert resolved[0].classification_value_code == "GENERATOR"
    assert resolved[0].class_type_value == "발전기"
