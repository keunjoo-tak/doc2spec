from __future__ import annotations

import json
import re

from doc2spec.domain.extraction.models import (
    ParsedDocument,
    TypeIdentificationItem,
    spec_extraction_item_schema,
    type_identification_item_schema,
)
from doc2spec.domain.rules.models import FieldRuleSpec, RuleBundle


DEFAULT_FORMAT_PROMPT = """Return a JSON object only.

Use this exact top-level JSON schema for Spec Extraction:
{schema}
"""


class DbPromptBuilder:
    """DB에 저장된 프롬프트와 키워드 정의를 조합해 LLM 입력을 생성한다."""

    _MAX_DOCUMENT_CONTEXT_CHARS = 12000

    def build_document_context(self, documents: list[ParsedDocument]) -> str:
        """문서 컨텍스트를 생성한다."""
        return self._build_document_context(documents)

    def build_classification_prompt(
        self,
        rule_bundle: RuleBundle,
        documents: list[ParsedDocument],
    ) -> tuple[str, str]:
        if not rule_bundle.classification_schemas:
            raise ValueError("조직별 classification schema가 없어 Type Identification을 수행할 수 없다.")
        system_prompt = rule_bundle.get_prompt_text_by_stage(
            "classification_system",
            default=rule_bundle.get_prompt_text_by_stage(
                "system",
                default="You are a team-specific engineering type identification engine. Return JSON only.",
            ),
        )
        classification_prompt = rule_bundle.get_prompt_text_by_stage("classification")
        if not classification_prompt:
            raise ValueError(
                "조직별 classification 프롬프트가 없다. prompt_template.stage='classification' 데이터를 확인해야 한다."
            )
        doc_context = self.build_document_context(documents)
        schema_context = [
            {
                "classification_name": schema.classification_name,
                "classification_code": schema.classification_code,
                "multi_product_yn": schema.multi_product_yn,
                "description": schema.description,
                "candidate_values": [
                    {
                        "value_code": value.value_code,
                        "value_name": value.value_name,
                        "description": value.description,
                    }
                    for value in schema.values
                ],
            }
            for schema in rule_bundle.classification_schemas
        ]
        user_prompt = (
            f"{classification_prompt}\n\n"
            f"[조직]\n{rule_bundle.organization.model_dump()}\n\n"
            f"[분류 스키마]\n{schema_context}\n\n"
            f"[문서]\n{doc_context}\n\n"
            "[Legacy Prompt Mapping]\n"
            "기존 팀 프롬프트에서 type_label, description, equipment_family, disambiguators를 요구하더라도 "
            "최종 출력은 반드시 아래 Results 스키마로 변환해야 한다.\n"
            f'- ClassType은 "{rule_bundle.classification_schemas[0].classification_code}"로 둔다.\n'
            "- ClassTypeValue는 candidate_values 중 하나의 canonical value_name으로 둔다.\n"
            "- 세부 식별자(type_label, rated_output, voltage, frequency, pole, model_or_tag, application 등)는 "
            "TypeComponents에 분해해 넣는다.\n"
            "- 문서에 후보를 뒷받침하는 근거가 있으면 Results를 비우지 않는다.\n\n"
            "[응답 규약]\n"
            "반드시 JSON 객체 하나만 반환한다.\n"
            "식별할 분류 기준이 없거나 판단이 불가능하면 Results에 빈 배열을 반환한다.\n"
            "ClassType은 classification_code 또는 classification_name과 정합되어야 한다.\n"
            "ClassTypeValue는 후보 value_name과 최대한 정합되어야 한다.\n"
            f"{json.dumps(type_identification_item_schema(), ensure_ascii=False, indent=2)}\n"
        )
        return system_prompt or "", user_prompt

    def build_group_field_extraction_prompt(
        self,
        format_prompt_fallback: str,
        rule_bundle: RuleBundle,
        documents: list[ParsedDocument],
        type_identification: TypeIdentificationItem,
        prompt_group: str,
        field_rules: list[FieldRuleSpec],
    ) -> tuple[str, str]:
        system_prompt = rule_bundle.get_prompt_text_by_stage(
            "detail_system",
            default=rule_bundle.get_prompt_text_by_stage(
                "system",
                default="You are a team-specific engineering specification extraction engine. Return JSON only.",
            ),
        )
        instruction_template = rule_bundle.get_prompt_text_by_stage(
            "detail_instruction",
            group_code=type_identification.classification_value_code,
            default=rule_bundle.get_prompt_text_by_stage("detail_instruction"),
        )
        if not instruction_template:
            raise ValueError(
                "조직별 detail_instruction 프롬프트가 없다. prompt_template.stage='detail_instruction' 데이터를 확인해야 한다."
            )
        format_prompt = rule_bundle.get_prompt_text_by_stage(
            "detail_format",
            default=self._resolve_format_prompt(format_prompt_fallback),
        )
        try:
            instruction_prompt = (instruction_template or "").format(
                switchgear_type=type_identification.class_type_value,
                class_type=type_identification.class_type,
                class_type_value=type_identification.class_type_value,
            )
        except KeyError:
            instruction_prompt = instruction_template or ""
        grouped_text = self._build_group_given_text(field_rules)
        doc_context = self.build_document_context(documents)
        type_context = {
            "ClassType": type_identification.class_type,
            "ClassTypeValue": type_identification.class_type_value,
            "TypeComponents": [component.model_dump(by_alias=True) for component in type_identification.type_components],
            "Evidence": [evidence.model_dump(by_alias=True) for evidence in type_identification.evidence],
        }
        user_prompt = (
            f"{instruction_prompt}\n\n"
            "[DB Structured Keyword Definitions]\n"
            f"{grouped_text}\n\n"
            "[Type Identification Result]\n"
            f"{type_context}\n\n"
            "[Resolved Runtime Context]\n"
            f'ClassTypeCode = "{type_identification.classification_code or ""}"\n'
            f'ClassTypeValueCode = "{type_identification.classification_value_code or ""}"\n'
            f'ProductKey = "{type_identification.product_key or ""}"\n'
            f'PromptGroup = "{prompt_group}"\n\n'
            "[Documents]\n"
            f"{doc_context}\n\n"
            "[Original Output Reference]\n"
            f"{format_prompt}\n\n"
            "[응답 규약]\n"
            "반드시 JSON 객체 하나만 반환한다.\n"
            "모든 결과는 Results 배열에 담아야 한다.\n"
            "문서 근거가 명확한 항목만 Results에 포함한다.\n"
            "근거가 없는 항목은 Not Found 행으로 나열하지 말고 아예 생략한다.\n"
            "Ambiguous 또는 Conflict는 실제로 충돌 근거가 있을 때만 포함한다.\n"
            "각 SpecCode는 최대 1회만 반환한다.\n"
            "각 결과의 Evidence는 가장 직접적인 근거 1건만 포함한다.\n"
            "Snippets는 200자 이내의 짧은 인용으로 유지한다.\n"
            "키워드 정의 목록 전체를 반복하거나 설명문을 길게 출력하지 않는다.\n"
            "SpecCode는 field_code 또는 serial_number와 정합되어야 한다.\n"
            f"{json.dumps(spec_extraction_item_schema(), ensure_ascii=False, indent=2)}\n"
        )
        return system_prompt or "", user_prompt

    def _build_document_context(self, documents: list[ParsedDocument]) -> str:
        sections = []
        for document in documents:
            sections.append(
                f"[문서명] {document.source_file}\n"
                f"[파싱 방식] {document.parse_method}\n"
                f"[문서 구조(JSON)]\n{self._normalize_document_json_for_prompt(document)}"
            )
        return "\n\n".join(sections)

    def _normalize_document_json_for_prompt(self, document: ParsedDocument) -> str:
        if document.lossless_json:
            normalized_payload = dict(document.lossless_json)
            text_content = document.text_content or normalized_payload.get("text_content") or ""
            if text_content:
                normalized_payload["text_content"] = self._normalize_text_for_prompt(str(text_content))
            serialized = json.dumps(normalized_payload, ensure_ascii=False, separators=(",", ":"))
            return serialized[: self._MAX_DOCUMENT_CONTEXT_CHARS]
        return self._normalize_text_for_prompt(document.markdown)

    def _normalize_text_for_prompt(self, markdown: str) -> str:
        lines = []
        blank_pending = False
        for raw_line in markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            line = raw_line.rstrip()
            if line.lstrip().startswith("|"):
                line = re.sub(r"[ \t]+", " ", line)
            else:
                line = re.sub(r"[ \t]{2,}", " ", line).strip()
            if not line:
                if not blank_pending:
                    lines.append("")
                blank_pending = True
                continue
            lines.append(line)
            blank_pending = False
        compact_markdown = "\n".join(lines).strip()
        return compact_markdown[: self._MAX_DOCUMENT_CONTEXT_CHARS]

    def _build_group_given_text(self, field_rules: list[FieldRuleSpec]) -> str:
        ordered_rules = sorted(field_rules, key=lambda item: (item.output_order, item.priority_order))
        sections = [
            "You will be provided with the following : ##GIVEN TEXT##",
            "",
            "GIVEN TEXT's FORMAT :",
            "# Serial Number",
            "# Category",
            "# Specification Item",
            "# Description",
            "# AI Extraction Logic",
            "",
        ]
        for rule in ordered_rules:
            sections.extend(
                [
                    f"# {rule.serial_number or rule.field_code}",
                    f"# {rule.category_name or rule.classification_code}",
                    f"# {rule.field_name}",
                    f'# "{rule.description}"',
                    "# AI Extraction Logic",
                    rule.extraction_rule or "- No extraction rule provided.",
                    "",
                ]
            )
        return "\n".join(sections).strip()

    def _resolve_format_prompt(self, format_prompt_fallback: str) -> str:
        schema_text = json.dumps(spec_extraction_item_schema(), ensure_ascii=False, indent=2)
        template = format_prompt_fallback or DEFAULT_FORMAT_PROMPT
        if "{schema}" in template:
            return template.format(schema=schema_text)
        return f"{template}\n\n[Structured Output Schema]\n{schema_text}"
