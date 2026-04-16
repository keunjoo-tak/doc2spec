from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, synonym

from doc2spec.infra.db.base import Base


class CodeMasterModel(Base):
    __tablename__ = "code_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_type: Mapped[str] = mapped_column(String(50), nullable=False)
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    parent_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    active_yn: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (UniqueConstraint("code_type", "code", name="uq_code_master_type_code"),)


class OrgUnitModel(Base):
    __tablename__ = "org_unit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_code: Mapped[str] = mapped_column(String(50), nullable=False)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    dept_code: Mapped[str] = mapped_column(String(50), nullable=False)
    dept_name: Mapped[str] = mapped_column(String(255), nullable=False)
    team_code: Mapped[str] = mapped_column(String(50), nullable=False)
    team_name: Mapped[str] = mapped_column(String(255), nullable=False)
    active_yn: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    classification_schemas: Mapped[list["ClassificationSchemaModel"]] = relationship(
        back_populates="org_unit"
    )
    field_definitions: Mapped[list["FieldDefinitionModel"]] = relationship(back_populates="org_unit")
    prompt_templates: Mapped[list["PromptTemplateModel"]] = relationship(back_populates="org_unit")

    __table_args__ = (
        UniqueConstraint("company_code", "dept_code", "team_code", name="uq_org_unit_codes"),
    )


class ClassificationSchemaModel(Base):
    __tablename__ = "classification_schema"

    id: Mapped[int] = mapped_column("classification_schema_id", Integer, primary_key=True, autoincrement=True)
    org_unit_id: Mapped[int] = mapped_column(ForeignKey("org_unit.id"), nullable=False)
    classification_name: Mapped[str] = mapped_column(String(255), nullable=False)
    classification_code: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    multi_product_yn: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active_yn: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    org_unit: Mapped[OrgUnitModel] = relationship(back_populates="classification_schemas")
    values: Mapped[list["ClassificationValueModel"]] = relationship(back_populates="schema")
    field_rules: Mapped[list["FieldRuleModel"]] = relationship(back_populates="classification_schema")

    class_type_name = synonym("classification_name")
    class_type_code = synonym("classification_code")

    __table_args__ = (
        UniqueConstraint("org_unit_id", "classification_code", name="uq_classification_schema_org_code"),
    )


class ClassificationValueModel(Base):
    __tablename__ = "classification_value"

    id: Mapped[int] = mapped_column("classification_value_id", Integer, primary_key=True, autoincrement=True)
    classification_schema_id: Mapped[int] = mapped_column(
        ForeignKey("classification_schema.classification_schema_id"), nullable=False
    )
    value_code: Mapped[str] = mapped_column(String(100), nullable=False)
    value_name: Mapped[str] = mapped_column(String(255), nullable=False)
    parent_value_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    active_yn: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    schema: Mapped[ClassificationSchemaModel] = relationship(back_populates="values")
    field_rules: Mapped[list["FieldRuleModel"]] = relationship(back_populates="classification_value")

    class_type_value_code = synonym("value_code")
    class_type_value_name = synonym("value_name")

    __table_args__ = (
        UniqueConstraint("classification_schema_id", "value_code", name="uq_classification_value_schema_code"),
    )


class FieldDefinitionModel(Base):
    __tablename__ = "field_definition"

    id: Mapped[int] = mapped_column("field_id", Integer, primary_key=True, autoincrement=True)
    org_unit_id: Mapped[int] = mapped_column(ForeignKey("org_unit.id"), nullable=False)
    field_code: Mapped[str] = mapped_column(String(100), nullable=False)
    field_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(100), nullable=True)
    output_format: Mapped[str] = mapped_column(String(100), nullable=False)
    required_yn: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    multi_product_yn: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active_yn: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    org_unit: Mapped[OrgUnitModel] = relationship(back_populates="field_definitions")
    field_rules: Mapped[list["FieldRuleModel"]] = relationship(back_populates="field_definition")
    prompt_metadata: Mapped["FieldPromptMetadataModel | None"] = relationship(
        back_populates="field_definition",
        uselist=False,
    )

    spec_code = synonym("field_code")
    spec_name = synonym("field_name")
    spec_description = synonym("description")
    spec_definition = synonym("definition")

    __table_args__ = (UniqueConstraint("org_unit_id", "field_code", name="uq_field_definition_org_code"),)


class FieldRuleModel(Base):
    __tablename__ = "field_rule"

    id: Mapped[int] = mapped_column("field_rule_id", Integer, primary_key=True, autoincrement=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("field_definition.field_id"), nullable=False)
    classification_schema_id: Mapped[int] = mapped_column(
        ForeignKey("classification_schema.classification_schema_id"),
        nullable=False,
    )
    classification_value_id: Mapped[int | None] = mapped_column(
        ForeignKey("classification_value.classification_value_id"),
        nullable=True,
    )
    synonyms: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority_docs: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_rule: Mapped[str] = mapped_column(Text, nullable=False)
    exceptions: Mapped[str | None] = mapped_column(Text, nullable=True)
    tacit_knowledge: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority_order: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    active_yn: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    field_definition: Mapped[FieldDefinitionModel] = relationship(back_populates="field_rules")
    classification_schema: Mapped[ClassificationSchemaModel] = relationship(back_populates="field_rules")
    classification_value: Mapped[ClassificationValueModel | None] = relationship(back_populates="field_rules")

    class_type_value_id = synonym("classification_value_id")


class FieldPromptMetadataModel(Base):
    __tablename__ = "field_prompt_metadata"

    field_id: Mapped[int] = mapped_column(ForeignKey("field_definition.field_id"), primary_key=True)
    serial_number: Mapped[str] = mapped_column(String(50), nullable=False)
    category_name: Mapped[str] = mapped_column(String(255), nullable=False)
    prompt_group: Mapped[str] = mapped_column(String(50), nullable=False)
    source_prompt_subject: Mapped[str | None] = mapped_column(String(100), nullable=True)
    output_order: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    field_definition: Mapped[FieldDefinitionModel] = relationship(back_populates="prompt_metadata")

    spec_category = synonym("category_name")


class PromptTemplateModel(Base):
    __tablename__ = "prompt_template"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_unit_id: Mapped[int] = mapped_column(ForeignKey("org_unit.id"), nullable=False)
    subject: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_type: Mapped[str] = mapped_column(String(50), nullable=False)
    stage: Mapped[str] = mapped_column(String(50), nullable=False)
    group_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    author: Mapped[str | None] = mapped_column(String(100), nullable=True)
    active_yn: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    org_unit: Mapped[OrgUnitModel] = relationship(back_populates="prompt_templates")

    __table_args__ = (
        UniqueConstraint("org_unit_id", "subject", "version", name="uq_prompt_template_org_subject_version"),
    )


class ExtractionCaseModel(Base):
    __tablename__ = "extraction_case"

    case_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    company_code: Mapped[str] = mapped_column(String(50), nullable=False)
    dept_code: Mapped[str] = mapped_column(String(50), nullable=False)
    team_code: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    documents: Mapped[list["CaseDocumentModel"]] = relationship(back_populates="case")


class CaseDocumentModel(Base):
    __tablename__ = "case_document"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("extraction_case.case_id"), nullable=False)
    file_name: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    case: Mapped[ExtractionCaseModel] = relationship(back_populates="documents")


class ProjectExtractionResultModel(Base):
    __tablename__ = "project_extraction_result"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(64), nullable=False)
    document_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    dept_code: Mapped[str] = mapped_column(String(50), nullable=False)
    product_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    classification_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    classification_value_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    field_code: Mapped[str] = mapped_column(String(100), nullable=False)
    extracted_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_document_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[str | None] = mapped_column(String(100), nullable=True)
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    class_type_code = synonym("classification_code")
    class_type_value_code = synonym("classification_value_code")
    spec_code = synonym("field_code")
    spec_value = synonym("extracted_value")


class TypeIdentificationResultModel(Base):
    __tablename__ = "type_identification_result"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("extraction_case.case_id"), nullable=False)
    company_code: Mapped[str] = mapped_column(String(50), nullable=False)
    dept_code: Mapped[str] = mapped_column(String(50), nullable=False)
    team_code: Mapped[str] = mapped_column(String(50), nullable=False)
    class_type: Mapped[str] = mapped_column(String(255), nullable=False)
    class_type_value: Mapped[str] = mapped_column(String(255), nullable=False)
    class_type_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    class_type_value_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    product_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    type_components_json: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )


class SpecExtractionResultModel(Base):
    __tablename__ = "spec_extraction_result"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("extraction_case.case_id"), nullable=False)
    company_code: Mapped[str] = mapped_column(String(50), nullable=False)
    dept_code: Mapped[str] = mapped_column(String(50), nullable=False)
    team_code: Mapped[str] = mapped_column(String(50), nullable=False)
    class_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    class_type_value: Mapped[str] = mapped_column(String(255), nullable=False)
    class_type_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    class_type_value_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    product_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    category: Mapped[str | None] = mapped_column(String(255), nullable=True)
    spec_code: Mapped[str] = mapped_column(String(100), nullable=False)
    spec_name: Mapped[str] = mapped_column(String(255), nullable=False)
    spec_value: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(100), nullable=True)
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
