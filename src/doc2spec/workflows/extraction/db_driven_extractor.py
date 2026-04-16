from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from doc2spec.domain.extraction.models import (
    ExtractionBatchMetric,
    ExtractionRuntimeMetrics,
    SourceEvidence,
    SpecExtractionEnvelope,
    SpecExtractionItem,
    TypeIdentificationEnvelope,
    TypeIdentificationItem,
    spec_extraction_item_schema,
    type_identification_item_schema,
)
from doc2spec.domain.rules.models import FieldRuleSpec, RuleBundle
from doc2spec.infra.llm.client import Qwen3Client
from doc2spec.workflows.extraction.db_prompt_builder import DbPromptBuilder


@dataclass(slots=True)
class _ExtractionBatch:
    batch_name: str
    prompt_group: str | None
    field_rules: list[FieldRuleSpec]
    estimated_input_tokens: int


class DbDrivenExtractionEngine:
    """DB 기반 프롬프트 번들로 2단계 추출을 수행한다."""

    def __init__(
        self,
        qwen_client: Qwen3Client,
        prompt_builder: DbPromptBuilder,
        *,
        max_parallel_calls: int = 3,
        max_input_tokens: int = 12000,
        max_new_tokens: int = 2048,
    ) -> None:
        self._qwen_client = qwen_client
        self._prompt_builder = prompt_builder
        self._max_parallel_calls = max(1, min(max_parallel_calls, 3))
        self._max_input_tokens = max_input_tokens
        self._max_new_tokens = max_new_tokens
        self._logger = logging.getLogger(__name__)

    def classify(
        self,
        rule_bundle: RuleBundle,
        documents,
    ) -> tuple[list[TypeIdentificationItem], int]:
        if not rule_bundle.classification_schemas:
            self._logger.info(
                "type identification skipped team_code=%s reason=no_classification_schema",
                rule_bundle.organization.team_code,
            )
            return [], 0
        if not rule_bundle.get_prompt_text_by_stage("classification"):
            self._logger.info(
                "type identification skipped team_code=%s reason=no_classification_prompt",
                rule_bundle.organization.team_code,
            )
            return [], 0

        self._logger.info(
            "type identification started team_code=%s document_count=%s",
            rule_bundle.organization.team_code,
            len(documents),
        )
        system_prompt, user_prompt = self._prompt_builder.build_classification_prompt(
            rule_bundle=rule_bundle,
            documents=documents,
        )
        estimated_input_tokens = self._qwen_client.estimate_message_tokens(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
        )
        envelope = self._qwen_client.generate_validated_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_schema=type_identification_item_schema(),
            response_model=TypeIdentificationEnvelope,
            max_new_tokens=1024,
        )
        results = self._resolve_type_identifications(envelope.results, rule_bundle)
        if not results:
            heuristic_results = self._heuristic_type_identifications(rule_bundle, documents)
            if heuristic_results:
                self._logger.info(
                    "type identification heuristic fallback applied team_code=%s result_count=%s",
                    rule_bundle.organization.team_code,
                    len(heuristic_results),
                )
                results = heuristic_results
        self._logger.info(
            "type identification completed team_code=%s result_count=%s estimated_input_tokens=%s",
            rule_bundle.organization.team_code,
            len(results),
            estimated_input_tokens,
        )
        return results, estimated_input_tokens

    def extract(
        self,
        format_prompt_fallback: str,
        rule_bundle: RuleBundle,
        documents,
        type_identifications: list[TypeIdentificationItem],
    ) -> tuple[list[SpecExtractionItem], ExtractionRuntimeMetrics]:
        self._logger.info(
            "spec extraction started team_code=%s type_identification_count=%s",
            rule_bundle.organization.team_code,
            len(type_identifications),
        )
        runtime_metrics = ExtractionRuntimeMetrics(
            document_tokens=self._qwen_client.estimate_tokens(
                self._prompt_builder.build_document_context(documents)
            ),
            max_parallel_calls=self._max_parallel_calls,
        )
        resolved_identifications = (
            type_identifications
            if type_identifications
            else [self._build_unclassified_identification(rule_bundle, documents)]
        )
        specs: list[SpecExtractionItem] = []

        for type_identification in resolved_identifications:
            self._logger.info(
                "planning extraction batches class_type=%s class_type_value=%s class_type_value_code=%s",
                type_identification.class_type,
                type_identification.class_type_value,
                type_identification.classification_value_code,
            )
            batches = self._plan_extraction_batches(
                format_prompt_fallback=format_prompt_fallback,
                rule_bundle=rule_bundle,
                documents=documents,
                type_identification=type_identification,
            )
            runtime_metrics.extraction_batches.extend(
                [
                    ExtractionBatchMetric(
                        batch_name=batch.batch_name,
                        prompt_group=batch.prompt_group,
                        field_count=len(batch.field_rules),
                        estimated_input_tokens=batch.estimated_input_tokens,
                    )
                    for batch in batches
                ]
            )
            for batch_results in self._run_batches_in_parallel(
                batches=batches,
                format_prompt_fallback=format_prompt_fallback,
                rule_bundle=rule_bundle,
                documents=documents,
                type_identification=type_identification,
            ):
                specs.extend(batch_results)
        self._logger.info(
            "spec extraction completed type_identification_count=%s extracted_spec_count=%s",
            len(resolved_identifications),
            len(specs),
        )
        return specs, runtime_metrics

    def _run_batches_in_parallel(
        self,
        *,
        batches: list[_ExtractionBatch],
        format_prompt_fallback: str,
        rule_bundle: RuleBundle,
        documents,
        type_identification: TypeIdentificationItem,
    ) -> list[list[SpecExtractionItem]]:
        if not batches:
            return []
        results: list[list[SpecExtractionItem]] = []
        max_workers = min(self._max_parallel_calls, len(batches))
        self._logger.info(
            "running extraction batches in parallel class_type_value=%s batch_count=%s max_workers=%s",
            type_identification.class_type_value,
            len(batches),
            max_workers,
        )
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(
                    self._execute_single_batch,
                    format_prompt_fallback,
                    rule_bundle,
                    documents,
                    type_identification,
                    batch,
                )
                for batch in batches
            ]
            for future in as_completed(futures):
                results.append(future.result())
        self._logger.info(
            "parallel batch execution completed class_type_value=%s completed_batch_count=%s",
            type_identification.class_type_value,
            len(results),
        )
        return results

    def _execute_single_batch(
        self,
        format_prompt_fallback: str,
        rule_bundle: RuleBundle,
        documents,
        type_identification: TypeIdentificationItem,
        batch: _ExtractionBatch,
    ) -> list[SpecExtractionItem]:
        self._logger.info(
            "batch execution started batch_name=%s prompt_group=%s field_count=%s estimated_input_tokens=%s",
            batch.batch_name,
            batch.prompt_group,
            len(batch.field_rules),
            batch.estimated_input_tokens,
        )
        system_prompt, user_prompt = self._prompt_builder.build_group_field_extraction_prompt(
            format_prompt_fallback=format_prompt_fallback,
            rule_bundle=rule_bundle,
            documents=documents,
            type_identification=type_identification,
            prompt_group=batch.prompt_group or batch.batch_name,
            field_rules=batch.field_rules,
        )
        envelope = self._qwen_client.generate_validated_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_schema=spec_extraction_item_schema(),
            response_model=SpecExtractionEnvelope,
            max_new_tokens=self._max_new_tokens,
        )
        parsed_specs = self._resolve_spec_results(
            results=envelope.results,
            type_identification=type_identification,
            group_rules=batch.field_rules,
            documents=documents,
        )
        self._logger.info(
            "batch execution completed batch_name=%s extracted_spec_count=%s",
            batch.batch_name,
            len(parsed_specs),
        )
        return parsed_specs

    def _plan_extraction_batches(
        self,
        *,
        format_prompt_fallback: str,
        rule_bundle: RuleBundle,
        documents,
        type_identification: TypeIdentificationItem,
    ) -> list[_ExtractionBatch]:
        applicable_rules = self._select_applicable_field_rules(
            rule_bundle.field_rules,
            type_identification.classification_value_code,
        )
        ordered_rules = sorted(
            applicable_rules,
            key=lambda item: (item.prompt_group or "", item.output_order, item.priority_order, item.field_code),
        )
        batches: list[_ExtractionBatch] = []
        current_rules: list[FieldRuleSpec] = []
        current_tokens = 0
        batch_index = 1

        for rule in ordered_rules:
            candidate_rules = current_rules + [rule]
            candidate_tokens = self._estimate_batch_tokens(
                format_prompt_fallback=format_prompt_fallback,
                rule_bundle=rule_bundle,
                documents=documents,
                type_identification=type_identification,
                field_rules=candidate_rules,
                prompt_group=rule.prompt_group,
            )
            if current_rules and candidate_tokens > self._max_input_tokens:
                batches.append(
                    self._make_batch(
                        batch_index=batch_index,
                        field_rules=current_rules,
                        estimated_input_tokens=current_tokens,
                    )
                )
                batch_index += 1
                current_rules = [rule]
                current_tokens = self._estimate_batch_tokens(
                    format_prompt_fallback=format_prompt_fallback,
                    rule_bundle=rule_bundle,
                    documents=documents,
                    type_identification=type_identification,
                    field_rules=current_rules,
                    prompt_group=rule.prompt_group,
                )
                continue
            current_rules = candidate_rules
            current_tokens = candidate_tokens

        if current_rules:
            batches.append(
                self._make_batch(
                    batch_index=batch_index,
                    field_rules=current_rules,
                    estimated_input_tokens=current_tokens,
                )
            )
        self._logger.info(
            "batch planning completed class_type_value=%s applicable_rule_count=%s batch_count=%s",
            type_identification.class_type_value,
            len(applicable_rules),
            len(batches),
        )
        return batches

    def _select_applicable_field_rules(
        self,
        field_rules: list[FieldRuleSpec],
        classification_value_code: str | None,
    ) -> list[FieldRuleSpec]:
        return [
            rule
            for rule in field_rules
            if rule.classification_value_code is None
            or (
                classification_value_code is not None
                and rule.classification_value_code == classification_value_code
            )
        ]

    def _make_batch(
        self,
        *,
        batch_index: int,
        field_rules: list[FieldRuleSpec],
        estimated_input_tokens: int,
    ) -> _ExtractionBatch:
        groups = [rule.prompt_group for rule in field_rules if rule.prompt_group]
        prompt_group = groups[0] if len(set(groups)) == 1 and groups else None
        batch_name = prompt_group or f"BATCH_{batch_index}"
        return _ExtractionBatch(
            batch_name=batch_name,
            prompt_group=prompt_group,
            field_rules=field_rules,
            estimated_input_tokens=estimated_input_tokens,
        )

    def _estimate_batch_tokens(
        self,
        *,
        format_prompt_fallback: str,
        rule_bundle: RuleBundle,
        documents,
        type_identification: TypeIdentificationItem,
        field_rules: list[FieldRuleSpec],
        prompt_group: str | None,
    ) -> int:
        system_prompt, user_prompt = self._prompt_builder.build_group_field_extraction_prompt(
            format_prompt_fallback=format_prompt_fallback,
            rule_bundle=rule_bundle,
            documents=documents,
            type_identification=type_identification,
            prompt_group=prompt_group or "BATCH",
            field_rules=field_rules,
        )
        return self._qwen_client.estimate_message_tokens(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
        )

    def _resolve_type_identifications(
        self,
        results: list[TypeIdentificationItem],
        rule_bundle: RuleBundle,
    ) -> list[TypeIdentificationItem]:
        resolved: list[TypeIdentificationItem] = []
        for item in results:
            schema = self._resolve_classification_schema(rule_bundle, item.class_type)
            value_code = self._resolve_classification_value_code(schema.values, item.class_type_value)
            product_key = value_code or self._slugify(item.class_type_value)
            resolved.append(
                item.model_copy(
                    update={
                        "classification_code": schema.classification_code,
                        "classification_value_code": value_code,
                        "product_key": product_key,
                        "class_type": schema.classification_code,
                    }
                )
            )
        return resolved

    def _resolve_classification_schema(self, rule_bundle: RuleBundle, class_type: str):
        normalized = self._normalize_for_match(class_type)
        for schema in rule_bundle.classification_schemas:
            if normalized in {
                self._normalize_for_match(schema.classification_code),
                self._normalize_for_match(schema.classification_name),
            }:
                return schema
        return rule_bundle.classification_schemas[0]

    def _resolve_classification_value_code(self, candidates, class_type_value: str) -> str | None:
        normalized = self._normalize_for_match(class_type_value)
        if not normalized:
            return None

        exact_matches: list[str] = []
        for candidate in candidates:
            code_norm = self._normalize_for_match(candidate.value_code)
            name_norm = self._normalize_for_match(candidate.value_name)
            description_norm = self._normalize_for_match(candidate.description or "")
            if normalized in {code_norm, name_norm, description_norm}:
                exact_matches.append(candidate.value_code)

        if exact_matches:
            return exact_matches[0]

        for candidate in candidates:
            code_norm = self._normalize_for_match(candidate.value_code)
            name_norm = self._normalize_for_match(candidate.value_name)
            description_norm = self._normalize_for_match(candidate.description or "")
            if normalized and (
                normalized in code_norm
                or normalized in name_norm
                or code_norm in normalized
                or name_norm in normalized
                or (description_norm and normalized in description_norm)
            ):
                return candidate.value_code
        return None

    def _heuristic_type_identifications(
        self,
        rule_bundle: RuleBundle,
        documents,
    ) -> list[TypeIdentificationItem]:
        if not rule_bundle.classification_schemas:
            return []
        schema = rule_bundle.classification_schemas[0]
        combined_text = "\n".join(self._document_search_text(document) for document in documents).casefold()
        matches: list[tuple[str, str, str]] = []
        for candidate in schema.values:
            for alias in self._candidate_aliases(candidate.value_code, candidate.value_name, candidate.description):
                if alias and alias in combined_text:
                    matches.append((candidate.value_code, candidate.value_name, alias))
                    break
        if len(matches) != 1:
            return []
        value_code, value_name, alias = matches[0]
        snippet = self._find_snippet(documents, alias)
        return [
            TypeIdentificationItem(
                ClassType=schema.classification_code,
                ClassTypeValue=value_name,
                TypeComponents=[
                    {
                        "ComponentName": "HeuristicMatch",
                        "ComponentValue": alias,
                    }
                ],
                Evidence=[
                    {
                        "DocTitle": documents[0].source_file if documents else "unknown",
                        "PageNum": "",
                        "Snippets": snippet,
                    }
                ],
                classification_code=schema.classification_code,
                classification_value_code=value_code,
                product_key=value_code,
            )
        ]

    def _resolve_spec_results(
        self,
        *,
        results: list[SpecExtractionItem],
        type_identification: TypeIdentificationItem,
        group_rules: list[FieldRuleSpec],
        documents,
    ) -> list[SpecExtractionItem]:
        resolved: list[SpecExtractionItem] = []
        for item in results:
            matching_rule = self._find_matching_rule(item, group_rules)
            if matching_rule is None:
                continue
            evidence = item.evidence or [
                SourceEvidence(
                    doc_title=documents[0].source_file if documents else "unknown",
                    page_num="",
                    snippets="",
                )
            ]
            resolved.append(
                item.model_copy(
                    update={
                        "class_type_value": type_identification.class_type_value,
                        "category": item.category or matching_rule.category_name or "",
                        "unit": item.unit or matching_rule.unit or "",
                        "evidence": evidence,
                        "class_type": type_identification.class_type,
                        "classification_code": type_identification.classification_code,
                        "classification_value_code": type_identification.classification_value_code,
                        "product_key": type_identification.product_key,
                    }
                )
            )
        return resolved

    def _find_matching_rule(
        self,
        item: SpecExtractionItem,
        group_rules: list[FieldRuleSpec],
    ) -> FieldRuleSpec | None:
        for rule in group_rules:
            if item.spec_code and item.spec_code in {rule.field_code, rule.serial_number}:
                return rule
            if item.spec_name and item.spec_name == rule.field_name:
                return rule
        return None

    def _build_unclassified_identification(
        self,
        rule_bundle: RuleBundle,
        documents,
    ) -> TypeIdentificationItem:
        evidence = [
            SourceEvidence(
                doc_title=documents[0].source_file if documents else "unknown",
                page_num="",
                snippets="Type Identification skipped",
            )
        ]
        primary_code = (
            rule_bundle.classification_schemas[0].classification_code
            if rule_bundle.classification_schemas
            else None
        )
        return TypeIdentificationItem(
            class_type=primary_code or "",
            class_type_value="UNSPECIFIED",
            type_components=[],
            evidence=evidence,
            classification_code=primary_code,
            classification_value_code=None,
            product_key="UNSPECIFIED",
        )

    def _normalize_for_match(self, value: str) -> str:
        return re.sub(r"[\W_]+", "", value.casefold(), flags=re.UNICODE)

    def _slugify(self, value_name: str) -> str:
        collapsed = re.sub(r"[^A-Za-z0-9]+", "_", value_name.upper()).strip("_")
        return collapsed or "UNKNOWN"

    def _candidate_aliases(self, value_code: str, value_name: str, description: str | None) -> set[str]:
        aliases = {
            value_code.casefold(),
            value_name.casefold(),
            (description or "").casefold(),
        }
        if "generator" in value_code.casefold() or "발전기" in value_name:
            aliases.update({"generator", "발전기", "genset"})
        if "alternator" in value_code.casefold() or "교류발전기" in value_name:
            aliases.update({"alternator", "교류발전기"})
        if "motor" in value_code.casefold() or "전동기" in value_name:
            aliases.update({"motor", "전동기", "induction motor"})
        return {alias for alias in aliases if alias}

    def _find_snippet(self, documents, alias: str) -> str:
        for document in documents:
            document_text = self._document_search_text(document)
            lowered = document_text.casefold()
            index = lowered.find(alias)
            if index == -1:
                continue
            start = max(0, index - 80)
            end = min(len(document_text), index + len(alias) + 120)
            return " ".join(document_text[start:end].split())[:200]
        return alias

    def _document_search_text(self, document) -> str:
        return document.text_content or document.markdown
