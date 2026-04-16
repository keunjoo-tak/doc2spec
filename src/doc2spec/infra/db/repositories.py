import logging
import json
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from doc2spec.domain.cases.models import AcceptedTask, CaseRecord, CaseStatus, OrganizationKey
from doc2spec.domain.extraction.models import SpecExtractionItem, TypeIdentificationItem
from doc2spec.domain.rules.models import (
    ClassificationSchemaSpec,
    ClassificationValueSpec,
    FieldRuleSpec,
    OrgUnitSpec,
    PromptTemplateSpec,
    RuleBundle,
)
from doc2spec.infra.db.keyword_assets import KeywordWorkbookBundle
from doc2spec.infra.db.models import (
    CaseDocumentModel,
    ClassificationSchemaModel,
    ClassificationValueModel,
    ExtractionCaseModel,
    FieldDefinitionModel,
    FieldPromptMetadataModel,
    FieldRuleModel,
    OrgUnitModel,
    PromptTemplateModel,
    ProjectExtractionResultModel,
    SpecExtractionResultModel,
    TypeIdentificationResultModel,
)

logger = logging.getLogger(__name__)


class OrganizationRepository:
    """조직 조회 저장소."""

    _ALIAS_CODE_MAP = {
        ("hd현대일렉트릭", "회전기설계부", "설계팀"): ("HDE", "B", "B01"),
        ("hd현대일렉트릭", "회전기 설계부", "설계팀"): ("HDE", "B", "B01"),
    }

    def __init__(self, session: Session) -> None:
        self._session = session

    def resolve(self, company: str, department: str, team: str) -> OrgUnitSpec:
        logger.info(
            "organization resolve started company=%s department=%s team=%s",
            company,
            department,
            team,
        )
        row = self._session.scalar(
            select(OrgUnitModel).where(
                OrgUnitModel.company_name == company,
                OrgUnitModel.dept_name == department,
                OrgUnitModel.team_name == team,
                OrgUnitModel.active_yn.is_(True),
            )
        )
        if row is None:
            alias_codes = self._ALIAS_CODE_MAP.get(
                (company.strip().casefold(), department.strip().casefold(), team.strip().casefold())
            )
            if alias_codes is not None:
                logger.info(
                    "organization resolve alias matched company=%s department=%s team=%s -> company_code=%s dept_code=%s team_code=%s",
                    company,
                    department,
                    team,
                    alias_codes[0],
                    alias_codes[1],
                    alias_codes[2],
                )
                row = self._session.scalar(
                    select(OrgUnitModel).where(
                        OrgUnitModel.company_code == alias_codes[0],
                        OrgUnitModel.dept_code == alias_codes[1],
                        OrgUnitModel.team_code == alias_codes[2],
                        OrgUnitModel.active_yn.is_(True),
                    )
                )
        if row is None:
            raise ValueError(f"조직 정보를 찾을 수 없다: {company} / {department} / {team}")
        logger.info(
            "organization resolve completed company_code=%s dept_code=%s team_code=%s",
            row.company_code,
            row.dept_code,
            row.team_code,
        )
        return OrgUnitSpec(
            company_code=row.company_code,
            company_name=row.company_name,
            dept_code=row.dept_code,
            dept_name=row.dept_name,
            team_code=row.team_code,
            team_name=row.team_name,
        )


class RuleRepository:
    """조직별 규칙 조회 저장소."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_rule_bundle(self, company: str, department: str, team: str) -> RuleBundle:
        logger.info(
            "rule bundle load started company=%s department=%s team=%s",
            company,
            department,
            team,
        )
        org_repo = OrganizationRepository(self._session)
        org = org_repo.resolve(company=company, department=department, team=team)
        org_row = self._session.scalar(
            select(OrgUnitModel).where(
                OrgUnitModel.company_code == org.company_code,
                OrgUnitModel.dept_code == org.dept_code,
                OrgUnitModel.team_code == org.team_code,
            )
        )
        assert org_row is not None
        schema_rows = self._session.scalars(
            select(ClassificationSchemaModel)
            .where(
                ClassificationSchemaModel.org_unit_id == org_row.id,
                ClassificationSchemaModel.active_yn.is_(True),
            )
            .order_by(ClassificationSchemaModel.id)
        ).all()
        classification_schemas = []
        latest_updated_at = None
        field_rules: list[FieldRuleSpec] = []
        prompt_templates = [
            PromptTemplateSpec(
                subject=prompt.subject,
                prompt_text=prompt.prompt_text,
                prompt_type=prompt.prompt_type,
                stage=prompt.stage,
                group_code=prompt.group_code,
                version=prompt.version,
                author=prompt.author,
            )
            for prompt in self._session.scalars(
                select(PromptTemplateModel)
                .where(
                    PromptTemplateModel.org_unit_id == org_row.id,
                    PromptTemplateModel.active_yn.is_(True),
                )
                .order_by(PromptTemplateModel.id)
            ).all()
        ]
        for prompt in self._session.scalars(
            select(PromptTemplateModel)
            .where(
                PromptTemplateModel.org_unit_id == org_row.id,
                PromptTemplateModel.active_yn.is_(True),
            )
        ).all():
            if latest_updated_at is None or prompt.updated_at > latest_updated_at:
                latest_updated_at = prompt.updated_at
        for schema in schema_rows:
            values = [
                ClassificationValueSpec(
                    value_code=value.value_code,
                    value_name=value.value_name,
                    description=value.description,
                )
                for value in schema.values
                if value.active_yn
            ]
            classification_schemas.append(
                ClassificationSchemaSpec(
                    classification_schema_id=schema.id,
                    classification_name=schema.classification_name,
                    classification_code=schema.classification_code,
                    description=schema.description,
                    multi_product_yn=schema.multi_product_yn,
                    values=values,
                )
            )
            for rule in schema.field_rules:
                if not rule.active_yn or not rule.field_definition.active_yn:
                    continue
                field_rules.append(
                    FieldRuleSpec(
                        field_id=rule.field_definition.id,
                        field_code=rule.field_definition.field_code,
                        field_name=rule.field_definition.field_name,
                        description=rule.field_definition.description,
                        definition=rule.field_definition.definition,
                        unit=rule.field_definition.unit,
                        output_format=rule.field_definition.output_format,
                        required_yn=rule.field_definition.required_yn,
                        multi_product_yn=rule.field_definition.multi_product_yn,
                        classification_schema_id=schema.id,
                        classification_code=schema.classification_code,
                        classification_value_code=(
                            rule.classification_value.value_code if rule.classification_value else None
                        ),
                        classification_value_name=(
                            rule.classification_value.value_name if rule.classification_value else None
                        ),
                        synonyms=rule.synonyms,
                        priority_docs=rule.priority_docs,
                        extraction_rule=rule.extraction_rule,
                        exceptions=rule.exceptions,
                        tacit_knowledge=rule.tacit_knowledge,
                        priority_order=rule.priority_order,
                        serial_number=(
                            rule.field_definition.prompt_metadata.serial_number
                            if rule.field_definition.prompt_metadata
                            else None
                        ),
                        category_name=(
                            rule.field_definition.prompt_metadata.category_name
                            if rule.field_definition.prompt_metadata
                            else None
                        ),
                        prompt_group=(
                            rule.field_definition.prompt_metadata.prompt_group
                            if rule.field_definition.prompt_metadata
                            else None
                        ),
                        source_prompt_subject=(
                            rule.field_definition.prompt_metadata.source_prompt_subject
                            if rule.field_definition.prompt_metadata
                            else None
                        ),
                        output_order=(
                            rule.field_definition.prompt_metadata.output_order
                            if rule.field_definition.prompt_metadata
                            else rule.priority_order
                        ),
                    )
                )
                if latest_updated_at is None or rule.field_definition.updated_at > latest_updated_at:
                    latest_updated_at = rule.field_definition.updated_at
        version = latest_updated_at.isoformat() if latest_updated_at is not None else "db-seed-v1"
        logger.info(
            "rule bundle load completed team_code=%s classification_schema_count=%s field_rule_count=%s prompt_template_count=%s version=%s",
            org.team_code,
            len(classification_schemas),
            len(field_rules),
            len(prompt_templates),
            version,
        )
        return RuleBundle(
            organization=org,
            classification_schemas=classification_schemas,
            field_rules=sorted(field_rules, key=lambda item: (item.output_order, item.priority_order)),
            prompt_templates=prompt_templates,
            version=version,
        )

    def import_keyword_workbook(
        self,
        *,
        company: str,
        department: str,
        team: str,
        bundle: KeywordWorkbookBundle,
        replace_existing: bool = False,
    ) -> RuleBundle:
        logger.info(
            "keyword workbook import started company=%s department=%s team=%s replace_existing=%s",
            company,
            department,
            team,
            replace_existing,
        )
        org = OrganizationRepository(self._session).resolve(company=company, department=department, team=team)
        if (bundle.company_name, bundle.department_name, bundle.team_name) != (
            org.company_name,
            org.dept_name,
            org.team_name,
        ):
            raise ValueError(
                "엑셀의 조직 정보와 요청 조직 정보가 일치하지 않는다: "
                f"{bundle.company_name} / {bundle.department_name} / {bundle.team_name}"
            )

        org_row = self._session.scalar(
            select(OrgUnitModel).where(
                OrgUnitModel.company_code == org.company_code,
                OrgUnitModel.dept_code == org.dept_code,
                OrgUnitModel.team_code == org.team_code,
            )
        )
        assert org_row is not None
        schema = self._session.scalar(
            select(ClassificationSchemaModel).where(
                ClassificationSchemaModel.org_unit_id == org_row.id,
                ClassificationSchemaModel.classification_code == bundle.classification_schema.classification_code,
            )
        )
        if schema is None:
            schema = ClassificationSchemaModel(
                org_unit_id=org_row.id,
                classification_name=bundle.classification_schema.classification_name,
                classification_code=bundle.classification_schema.classification_code,
                description=bundle.classification_schema.description,
                multi_product_yn=bundle.classification_schema.multi_product_yn,
                active_yn=True,
            )
            self._session.add(schema)
            self._session.flush()
        else:
            schema.classification_name = bundle.classification_schema.classification_name
            schema.description = bundle.classification_schema.description
            schema.multi_product_yn = bundle.classification_schema.multi_product_yn
            schema.active_yn = True

        if replace_existing:
            self._deactivate_existing_prompt_assets(org_row.id)
            self._deactivate_existing_field_assets(org_row.id, schema.id)

        self._upsert_prompt_templates(org_row.id, bundle.prompt_templates)
        classification_value_map = self._upsert_classification_values(schema.id, bundle.keyword_fields)
        self._upsert_keyword_fields(org_row.id, schema.id, bundle.keyword_fields, classification_value_map)
        self._session.commit()
        logger.info(
            "keyword workbook import committed team_code=%s classification_code=%s prompt_template_count=%s keyword_field_count=%s",
            org.team_code,
            bundle.classification_schema.classification_code,
            len(bundle.prompt_templates),
            len(bundle.keyword_fields),
        )
        return self.get_rule_bundle(company=company, department=department, team=team)

    def _deactivate_existing_prompt_assets(self, org_unit_id: int) -> None:
        for row in self._session.scalars(
            select(PromptTemplateModel).where(PromptTemplateModel.org_unit_id == org_unit_id)
        ).all():
            row.active_yn = False

    def _deactivate_existing_field_assets(self, org_unit_id: int, classification_schema_id: int) -> None:
        for field in self._session.scalars(
            select(FieldDefinitionModel).where(FieldDefinitionModel.org_unit_id == org_unit_id)
        ).all():
            if field.prompt_metadata:
                field.active_yn = False
        for rule in self._session.scalars(
            select(FieldRuleModel).where(FieldRuleModel.classification_schema_id == classification_schema_id)
        ).all():
            rule.active_yn = False

    def _upsert_prompt_templates(self, org_unit_id: int, prompt_templates) -> None:
        existing = {
            prompt.subject: prompt
            for prompt in self._session.scalars(
                select(PromptTemplateModel).where(PromptTemplateModel.org_unit_id == org_unit_id)
            ).all()
        }
        for prompt in prompt_templates:
            row = existing.get(prompt.subject)
            if row is None:
                self._session.add(
                    PromptTemplateModel(
                        org_unit_id=org_unit_id,
                        subject=prompt.subject,
                        prompt_text=prompt.prompt_text,
                        prompt_type=prompt.prompt_type,
                        stage=prompt.stage,
                        group_code=prompt.group_code,
                        version=prompt.version,
                        author=prompt.author,
                        active_yn=True,
                    )
                )
                continue
            row.prompt_text = prompt.prompt_text
            row.prompt_type = prompt.prompt_type
            row.stage = prompt.stage
            row.group_code = prompt.group_code
            row.version = prompt.version
            row.author = prompt.author
            row.active_yn = True

    def _upsert_classification_values(self, classification_schema_id: int, keyword_fields) -> dict[str, int]:
        existing_values = {
            value.value_code: value
            for value in self._session.scalars(
                select(ClassificationValueModel).where(
                    ClassificationValueModel.classification_schema_id == classification_schema_id
                )
            ).all()
        }
        for field in keyword_fields:
            if not field.classification_value_code:
                continue
            row = existing_values.get(field.classification_value_code)
            if row is None:
                row = ClassificationValueModel(
                    classification_schema_id=classification_schema_id,
                    value_code=field.classification_value_code,
                    value_name=field.classification_value_name or field.classification_value_code,
                    description=None,
                    active_yn=True,
                )
                self._session.add(row)
                self._session.flush()
                existing_values[field.classification_value_code] = row
            else:
                row.value_name = field.classification_value_name or row.value_name
                row.active_yn = True
        return {code: row.id for code, row in existing_values.items()}

    def _upsert_keyword_fields(
        self,
        org_unit_id: int,
        classification_schema_id: int,
        keyword_fields,
        classification_value_map: dict[str, int],
    ) -> None:
        existing_fields = {
            field.field_code: field
            for field in self._session.scalars(
                select(FieldDefinitionModel).where(FieldDefinitionModel.org_unit_id == org_unit_id)
            ).all()
        }
        for field in keyword_fields:
            field_row = existing_fields.get(field.field_code)
            if field_row is None:
                field_row = FieldDefinitionModel(
                    org_unit_id=org_unit_id,
                    field_code=field.field_code,
                    field_name=field.field_name,
                    description=field.description,
                    definition=field.definition,
                    unit=field.unit,
                    output_format=field.output_format,
                    required_yn=field.required_yn,
                    multi_product_yn=field.multi_product_yn,
                    active_yn=True,
                    created_by="xlsx_import",
                )
                self._session.add(field_row)
                self._session.flush()
                existing_fields[field.field_code] = field_row
            else:
                field_row.field_name = field.field_name
                field_row.description = field.description
                field_row.definition = field.definition
                field_row.unit = field.unit
                field_row.output_format = field.output_format
                field_row.required_yn = field.required_yn
                field_row.multi_product_yn = field.multi_product_yn
                field_row.active_yn = True

            if field_row.prompt_metadata is None:
                self._session.add(
                    FieldPromptMetadataModel(
                        field_id=field_row.id,
                        serial_number=field.serial_number,
                        category_name=field.category_name,
                        prompt_group=field.prompt_group,
                        source_prompt_subject=field.source_prompt_subject,
                        output_order=field.output_order,
                    )
                )
            else:
                field_row.prompt_metadata.serial_number = field.serial_number
                field_row.prompt_metadata.category_name = field.category_name
                field_row.prompt_metadata.prompt_group = field.prompt_group
                field_row.prompt_metadata.source_prompt_subject = field.source_prompt_subject
                field_row.prompt_metadata.output_order = field.output_order

            classification_value_id = (
                classification_value_map.get(field.classification_value_code)
                if field.classification_value_code
                else None
            )
            rule_query = select(FieldRuleModel).where(
                FieldRuleModel.field_id == field_row.id,
                FieldRuleModel.classification_schema_id == classification_schema_id,
            )
            if classification_value_id is None:
                rule_query = rule_query.where(FieldRuleModel.classification_value_id.is_(None))
            else:
                rule_query = rule_query.where(FieldRuleModel.classification_value_id == classification_value_id)
            rule_row = self._session.scalar(
                rule_query
            )
            if rule_row is None:
                self._session.add(
                    FieldRuleModel(
                        field_id=field_row.id,
                        classification_schema_id=classification_schema_id,
                        classification_value_id=classification_value_id,
                        synonyms=field.synonyms,
                        priority_docs=field.priority_docs,
                        extraction_rule=field.extraction_rule,
                        exceptions=field.exceptions,
                        tacit_knowledge=field.tacit_knowledge,
                        priority_order=field.output_order,
                        active_yn=True,
                    )
                )
            else:
                rule_row.synonyms = field.synonyms
                rule_row.priority_docs = field.priority_docs
                rule_row.extraction_rule = field.extraction_rule
                rule_row.exceptions = field.exceptions
                rule_row.tacit_knowledge = field.tacit_knowledge
                rule_row.priority_order = field.output_order
                rule_row.classification_value_id = classification_value_id
                rule_row.active_yn = True


class CaseRepository:
    """추출 케이스 저장소."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_case(
        self,
        organization: OrgUnitSpec,
        file_names: list[str],
        policy_version: str,
        model_version: str,
        status: str = CaseStatus.PENDING,
    ) -> CaseRecord:
        case_id = str(uuid4())
        logger.info(
            "case create started case_id=%s company_code=%s dept_code=%s team_code=%s file_count=%s status=%s",
            case_id,
            organization.company_code,
            organization.dept_code,
            organization.team_code,
            len(file_names),
            status,
        )
        self._session.add(
            ExtractionCaseModel(
                case_id=case_id,
                company_code=organization.company_code,
                dept_code=organization.dept_code,
                team_code=organization.team_code,
                status=str(status),
                policy_version=policy_version,
                model_version=model_version,
            )
        )
        for file_name in file_names:
            self._session.add(
                CaseDocumentModel(case_id=case_id, file_name=file_name, content_type="application/octet-stream")
            )
        self._session.commit()
        logger.info("case create committed case_id=%s", case_id)
        return CaseRecord(
            case_id=case_id,
            organization=OrganizationKey(
                company=organization.company_name,
                department=organization.dept_name,
                team=organization.team_name,
            ),
            file_names=file_names,
            policy_version=policy_version,
            model_version=model_version,
            status=CaseStatus(status),
        )

    def update_status(self, case_id: str, status: str) -> None:
        logger.info("case status update started case_id=%s status=%s", case_id, status)
        row = self._session.get(ExtractionCaseModel, case_id)
        if row is None:
            raise ValueError(f"케이스를 찾을 수 없다: {case_id}")
        row.status = status
        self._session.commit()
        logger.info("case status update committed case_id=%s status=%s", case_id, status)


class ResultRepository:
    """추출 결과 저장소."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def replace_results(
        self,
        *,
        case_id: str,
        company_code: str,
        dept_code: str,
        team_code: str,
        type_identifications: list[TypeIdentificationItem],
        specs: list[SpecExtractionItem],
    ) -> None:
        logger.info(
            "result replace started case_id=%s dept_code=%s type_identification_count=%s spec_count=%s",
            case_id,
            dept_code,
            len(type_identifications),
            len(specs),
        )
        self._session.execute(
            delete(TypeIdentificationResultModel).where(TypeIdentificationResultModel.case_id == case_id)
        )
        self._session.execute(
            delete(SpecExtractionResultModel).where(SpecExtractionResultModel.case_id == case_id)
        )
        self._session.execute(
            delete(ProjectExtractionResultModel).where(ProjectExtractionResultModel.project_id == case_id)
        )
        for item in type_identifications:
            self._session.add(
                TypeIdentificationResultModel(
                    case_id=case_id,
                    company_code=company_code,
                    dept_code=dept_code,
                    team_code=team_code,
                    class_type=item.class_type,
                    class_type_value=item.class_type_value,
                    class_type_code=item.classification_code,
                    class_type_value_code=item.classification_value_code,
                    product_key=item.product_key,
                    type_components_json=json.dumps(
                        [component.model_dump(by_alias=True) for component in item.type_components],
                        ensure_ascii=False,
                    ),
                    evidence_json=json.dumps(
                        [evidence.model_dump(by_alias=True) for evidence in item.evidence],
                        ensure_ascii=False,
                    ),
                )
            )
        for spec in specs:
            evidence_json = json.dumps(
                [evidence.model_dump(by_alias=True) for evidence in spec.evidence],
                ensure_ascii=False,
            )
            self._session.add(
                SpecExtractionResultModel(
                    case_id=case_id,
                    company_code=company_code,
                    dept_code=dept_code,
                    team_code=team_code,
                    class_type=spec.class_type,
                    class_type_value=spec.class_type_value,
                    class_type_code=spec.classification_code,
                    class_type_value_code=spec.classification_value_code,
                    product_key=spec.product_key,
                    category=spec.category or None,
                    spec_code=spec.spec_code,
                    spec_name=spec.spec_name,
                    spec_value=spec.spec_value,
                    unit=spec.unit or None,
                    evidence_json=evidence_json,
                    status=spec.status.value,
                )
            )
            first_evidence = spec.evidence[0] if spec.evidence else None
            self._session.add(
                ProjectExtractionResultModel(
                    project_id=case_id,
                    document_id=first_evidence.doc_title if first_evidence else None,
                    dept_code=dept_code,
                    product_key=spec.product_key,
                    classification_code=spec.classification_code,
                    classification_value_code=spec.classification_value_code,
                    field_code=spec.spec_code,
                    extracted_value=spec.spec_value,
                    normalized_value=spec.spec_value,
                    evidence_text=first_evidence.snippets if first_evidence else None,
                    source_document_type="pdf",
                    confidence_score=None,
                    review_status=spec.status.value,
                )
            )
        self._session.commit()
        logger.info(
            "result replace committed case_id=%s dept_code=%s type_identification_count=%s spec_count=%s",
            case_id,
            dept_code,
            len(type_identifications),
            len(specs),
        )
