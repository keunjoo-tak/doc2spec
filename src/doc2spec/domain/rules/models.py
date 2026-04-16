from pydantic import BaseModel, Field


class OrgUnitSpec(BaseModel):
    """조직 단위."""

    company_code: str
    company_name: str
    dept_code: str
    dept_name: str
    team_code: str
    team_name: str


class ClassificationValueSpec(BaseModel):
    """분류값 정의."""

    value_code: str
    value_name: str
    description: str | None = None

    @property
    def class_type_value_code(self) -> str:
        return self.value_code

    @property
    def class_type_value_name(self) -> str:
        return self.value_name


class ClassificationSchemaSpec(BaseModel):
    """분류 체계 정의."""

    classification_schema_id: int
    classification_name: str
    classification_code: str
    description: str | None = None
    multi_product_yn: bool = False
    values: list[ClassificationValueSpec] = Field(default_factory=list)

    @property
    def class_type_code(self) -> str:
        return self.classification_code

    @property
    def class_type_name(self) -> str:
        return self.classification_name


class FieldRuleSpec(BaseModel):
    """필드 추출 규칙 정의."""

    field_id: int
    field_code: str
    field_name: str
    description: str
    definition: str
    unit: str | None = None
    output_format: str
    required_yn: bool
    multi_product_yn: bool
    classification_schema_id: int
    classification_code: str
    classification_value_code: str | None = None
    classification_value_name: str | None = None
    synonyms: str | None = None
    priority_docs: str | None = None
    extraction_rule: str
    exceptions: str | None = None
    tacit_knowledge: str | None = None
    priority_order: int = 1
    serial_number: str | None = None
    category_name: str | None = None
    prompt_group: str | None = None
    source_prompt_subject: str | None = None
    output_order: int = 1

    @property
    def spec_code(self) -> str:
        return self.field_code

    @property
    def spec_name(self) -> str:
        return self.field_name

    @property
    def spec_category(self) -> str | None:
        return self.category_name

    @property
    def spec_description(self) -> str:
        return self.description

    @property
    def class_type_code(self) -> str:
        return self.classification_code

    @property
    def class_type_value_code(self) -> str | None:
        return self.classification_value_code

    @property
    def class_type_value_name(self) -> str | None:
        return self.classification_value_name


class PromptTemplateSpec(BaseModel):
    """조직별 프롬프트 템플릿."""

    subject: str
    prompt_text: str
    prompt_type: str
    stage: str
    group_code: str | None = None
    version: int | None = None
    author: str | None = None


class RuleImportResponse(BaseModel):
    """엑셀 규칙 업로드 응답."""

    company_code: str
    dept_code: str
    team_code: str
    classification_code: str
    class_type_code: str
    imported_prompt_templates: int
    imported_fields: int
    imported_spec_definitions: int
    replace_existing: bool
    policy_version: str


class RuleBundle(BaseModel):
    """조직별 규칙 번들."""

    organization: OrgUnitSpec
    classification_schemas: list[ClassificationSchemaSpec]
    field_rules: list[FieldRuleSpec]
    prompt_templates: list[PromptTemplateSpec] = Field(default_factory=list)
    version: str

    def get_prompt_text(self, subject: str, default: str | None = None) -> str | None:
        for prompt in self.prompt_templates:
            if prompt.subject == subject:
                return prompt.prompt_text
        return default

    def get_prompt_text_by_stage(
        self,
        stage: str,
        *,
        group_code: str | None = None,
        default: str | None = None,
    ) -> str | None:
        for prompt in self.prompt_templates:
            if prompt.stage != stage:
                continue
            if group_code is not None and prompt.group_code != group_code:
                continue
            return prompt.prompt_text
        return default

    def get_prompt_groups(self) -> list[str]:
        groups = [rule.prompt_group for rule in self.field_rules if rule.prompt_group]
        ordered = sorted({group for group in groups if group}, key=lambda value: value)
        return ordered


class ClassificationSelectionValue(BaseModel):
    """선택된 분류값."""

    value_code: str
    value_name: str
    product_key: str
    evidence_text: str


class ClassificationSelection(BaseModel):
    """분류 결과."""

    classification_code: str
    classification_name: str
    selected_values: list[ClassificationSelectionValue] = Field(default_factory=list)
