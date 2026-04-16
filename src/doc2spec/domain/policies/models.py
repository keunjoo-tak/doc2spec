from pydantic import BaseModel, Field


class ExtractionField(BaseModel):
    """팀별 추출 대상 필드 정의."""

    key: str
    display_name: str
    value_format: str
    unit: str | None = None
    priority: int = 1
    synonyms: list[str] = Field(default_factory=list)


class TacitKnowledge(BaseModel):
    """암묵지와 예외 팁."""

    title: str
    description: str


class ExtractionPolicy(BaseModel):
    """조직 키에 대응하는 추출 정책."""

    policy_id: str
    version: str
    company: str
    department: str
    team: str
    fields: list[ExtractionField]
    tacit_knowledge: list[TacitKnowledge] = Field(default_factory=list)
    output_schema_name: str
    preferred_documents: list[str] = Field(default_factory=list)
    model_version: str = "qwen3"

