from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SourceEvidence(BaseModel):
    """문서 근거 정보."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    doc_title: str = Field(alias="DocTitle")
    page_num: str = Field(alias="PageNum")
    snippets: str = Field(alias="Snippets")


class TypeComponent(BaseModel):
    """타입 식별 구성 요소."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    component_name: str = Field(alias="ComponentName")
    component_value: str | float | bool = Field(alias="ComponentValue")


class TypeIdentificationItem(BaseModel):
    """1차 Type Identification 결과."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    class_type: str = Field(alias="ClassType")
    class_type_value: str = Field(alias="ClassTypeValue")
    type_components: list[TypeComponent] = Field(default_factory=list, alias="TypeComponents")
    evidence: list[SourceEvidence] = Field(default_factory=list, alias="Evidence")
    classification_code: str | None = Field(default=None, exclude=True)
    classification_value_code: str | None = Field(default=None, exclude=True)
    product_key: str | None = Field(default=None, exclude=True)


class TypeIdentificationEnvelope(BaseModel):
    """다건 식별을 위한 내부 래퍼."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    results: list[TypeIdentificationItem] = Field(default_factory=list, alias="Results")


class SpecStatus(str, Enum):
    FOUND = "Found"
    NOT_FOUND = "Not Found"
    AMBIGUOUS = "Ambiguous"
    CONFLICT = "Conflict"


class SpecExtractionItem(BaseModel):
    """2차 Spec Extraction 결과."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    class_type_value: str = Field(alias="ClassTypeValue")
    category: str = Field(default="", alias="Category")
    spec_code: str = Field(alias="SpecCode")
    spec_name: str = Field(alias="SpecName")
    spec_value: str = Field(alias="SpecValue")
    unit: str = Field(default="", alias="Unit")
    evidence: list[SourceEvidence] = Field(default_factory=list, alias="Evidence")
    status: SpecStatus = Field(alias="Status")
    class_type: str | None = Field(default=None, exclude=True)
    classification_code: str | None = Field(default=None, exclude=True)
    classification_value_code: str | None = Field(default=None, exclude=True)
    product_key: str | None = Field(default=None, exclude=True)


class SpecExtractionEnvelope(BaseModel):
    """다건 스펙 추출을 위한 내부 래퍼."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    results: list[SpecExtractionItem] = Field(default_factory=list, alias="Results")


class ParsedDocument(BaseModel):
    """파싱된 문서 표현."""

    source_file: str
    lossless_json: dict[str, Any] | None = None
    text_content: str = ""
    markdown: str = ""
    parse_method: str = "docling"


class ExtractionBatchMetric(BaseModel):
    """배치 단위 추출 메트릭."""

    batch_name: str
    prompt_group: str | None = None
    field_count: int
    estimated_input_tokens: int


class ExtractionRuntimeMetrics(BaseModel):
    """추출 런타임 메트릭."""

    document_tokens: int = 0
    type_identification_input_tokens: int = 0
    max_parallel_calls: int = 1
    extraction_batches: list[ExtractionBatchMetric] = Field(default_factory=list)


class ExtractionRunResult(BaseModel):
    """문서 묶음 추출 결과."""

    type_identifications: list[TypeIdentificationItem] = Field(default_factory=list)
    extracted_specs: list[SpecExtractionItem] = Field(default_factory=list)
    prompt_context: str
    parsed_documents: list[ParsedDocument]
    runtime_metrics: ExtractionRuntimeMetrics = Field(default_factory=ExtractionRuntimeMetrics)
    extraction_method: str = "db_qwen3"


class ExtractionExecutionResponse(BaseModel):
    """동기 추출 API 응답."""

    case_id: str
    company_code: str
    dept_code: str
    team_code: str
    type_identifications: list[TypeIdentificationItem] = Field(default_factory=list)
    extracted_specs: list[SpecExtractionItem] = Field(default_factory=list)
    extraction_method: str


def type_identification_item_schema() -> dict[str, Any]:
    """INSTRUCTION2.md 기준 1차 응답 스키마를 반환한다."""
    return TypeIdentificationEnvelope.model_json_schema(by_alias=True)


def spec_extraction_item_schema() -> dict[str, Any]:
    """INSTRUCTION2.md 기준 2차 응답 스키마를 반환한다."""
    return SpecExtractionEnvelope.model_json_schema(by_alias=True)
