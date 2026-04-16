import logging
import time

from doc2spec.domain.extraction.models import ExtractionRunResult
from doc2spec.domain.rules.models import RuleBundle
from doc2spec.workflows.extraction.db_driven_extractor import DbDrivenExtractionEngine
from doc2spec.workflows.extraction.prompt_loader import PromptLoader
from doc2spec.workflows.extraction.document_bundle_parser import DocumentBundleParser


class ExtractionRuntime:
    """문서 파싱과 DB 규칙 기반 추출을 수행하는 런타임."""

    def __init__(
        self,
        document_parser: DocumentBundleParser,
        prompt_loader: PromptLoader,
        extraction_engine: DbDrivenExtractionEngine,
    ) -> None:
        self._document_parser = document_parser
        self._prompt_loader = prompt_loader
        self._extraction_engine = extraction_engine
        self._logger = logging.getLogger(__name__)

    def run_for_files(self, file_paths: list[str], rule_bundle: RuleBundle) -> ExtractionRunResult:
        """문서 묶음에 대해 추출을 수행한다."""
        started_at = time.perf_counter()
        self._logger.info(
            "runtime started team_code=%s file_count=%s files=%s",
            rule_bundle.organization.team_code,
            len(file_paths),
            file_paths,
        )
        format_prompt_context = self._prompt_loader.load()
        self._logger.info("runtime format prompt loaded chars=%s", len(format_prompt_context))
        parsed_documents = self._document_parser.parse_files(file_paths)
        self._logger.info(
            "runtime documents parsed count=%s parse_methods=%s",
            len(parsed_documents),
            [document.parse_method for document in parsed_documents],
        )
        type_identifications, type_identification_input_tokens = self._extraction_engine.classify(
            rule_bundle=rule_bundle,
            documents=parsed_documents,
        )
        self._logger.info(
            "runtime type identification completed count=%s estimated_input_tokens=%s",
            len(type_identifications),
            type_identification_input_tokens,
        )
        extracted_specs, runtime_metrics = self._extraction_engine.extract(
            format_prompt_fallback=format_prompt_context,
            rule_bundle=rule_bundle,
            documents=parsed_documents,
            type_identifications=type_identifications,
        )
        runtime_metrics.type_identification_input_tokens = type_identification_input_tokens
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        self._logger.info(
            "runtime completed type_identification_count=%s extracted_spec_count=%s batch_count=%s elapsed_ms=%.2f",
            len(type_identifications),
            len(extracted_specs),
            len(runtime_metrics.extraction_batches),
            elapsed_ms,
        )
        return ExtractionRunResult(
            type_identifications=type_identifications,
            extracted_specs=extracted_specs,
            prompt_context=self._build_prompt_context_summary(rule_bundle, runtime_metrics),
            parsed_documents=parsed_documents,
            runtime_metrics=runtime_metrics,
            extraction_method="db_qwen3",
        )

    def _build_prompt_context_summary(self, rule_bundle: RuleBundle, runtime_metrics) -> str:
        stages = [prompt.stage for prompt in rule_bundle.prompt_templates]
        unique_stages = ", ".join(sorted(set(stages))) if stages else "none"
        return (
            f"team_db_prompts[{rule_bundle.organization.team_code}]: {unique_stages}; "
            f"doc_tokens={runtime_metrics.document_tokens}; "
            f"type_identification_tokens={runtime_metrics.type_identification_input_tokens}; "
            f"batches={len(runtime_metrics.extraction_batches)}; "
            f"max_parallel={runtime_metrics.max_parallel_calls}"
        )
