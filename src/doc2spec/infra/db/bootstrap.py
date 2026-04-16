from pathlib import Path
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from doc2spec.infra.db.base import Base
from doc2spec.infra.db.keyword_assets import load_fupsheet_prompt_bundle, load_rotating_prompt_bundle
from doc2spec.infra.db.models import (
    ClassificationSchemaModel,
    ClassificationValueModel,
    CodeMasterModel,
    FieldDefinitionModel,
    FieldPromptMetadataModel,
    FieldRuleModel,
    OrgUnitModel,
    PromptTemplateModel,
)

_ORG_UNITS = [
    ("HDKSOE", "HD한국조선해양", "AIA", "AI 가속화실", "AIA01", "AI플랫폼팀"),
    ("HDKSOE", "HD한국조선해양", "AIP", "AI PM실", "AIP01", "설계 PM팀"),
    ("HDHI", "HD현대중공업", "BSD1", "기본설계1부", "BSD101", "설계1팀"),
    ("HDHI", "HD현대중공업", "BSD2", "기본설계2부", "BSD201", "설계2팀"),
    ("HDE", "HD현대일렉트릭", "CB", "고압차단기 설계부", "CB01", "견적팀"),
    ("HDE", "HD현대일렉트릭", "CB", "고압차단기 설계부", "CB02", "설계팀"),
    ("HDE", "HD현대일렉트릭", "RT", "회전기 설계부", "RT01", "회전기설계1팀"),
    ("HDE", "HD현대일렉트릭", "TR", "변압기설계", "TR01", "변압기기본설계팀"),
    ("HSHI", "HD현대삼호", "SHD1", "삼호기본설계1부", "SHD101", "삼호설계1팀"),
    ("HSHI", "HD현대삼호", "SHD1", "삼호기본설계1부", "SHD102", "삼호설계2팀"),
    ("HDX", "HD현대", "FIN", "재무지원실", "FIN01", "재무1팀"),
    ("HDX", "HD현대", "HR", "HR지원실", "HR01", "HR솔루션팀"),
    ("HDHI", "HD현대중공업", "A", "조선 전장설계", "A01", "선박전장기본설계팀"),
    ("HDE", "HD현대일렉트릭", "B", "전력기기 회전기설계", "B01", "회전기설계1팀"),
    ("HDE", "HD현대일렉트릭", "C", "전력기기 고압차단기설계", "C01", "고압차단기설계팀"),
    ("HDE", "HD현대일렉트릭", "D", "전력기기 변압기설계", "D01", "변압기기본설계팀"),
]

_FIELD_RULE_ROWS = [
    {
        "company_code": "HDHI",
        "company_name": "HD현대중공업",
        "dept_code": "A",
        "dept_name": "조선 전장설계",
        "team_code": "A01",
        "team_name": "선박전장기본설계팀",
        "classification_name": "설계 대상 유형",
        "classification_code": "DESIGN_CONTEXT",
        "classification_value_name": "선박 전장설계 공통",
        "classification_value_code": "SHIP_ELEC_COMMON",
        "field_name": "Main Power Source",
        "field_code": "MAIN_POWER_SOURCE",
        "description": "선박 주전원 방식",
        "definition": "선박의 주요 전원 공급 방식 또는 전원 계통 구성",
        "unit": None,
        "synonyms": "주전원, 메인 파워, 주 배전 전원",
        "priority_docs": "고객 주문서 > 고객 사양문서 > 일반 사양문서 > 사내 설계 규정",
        "extraction_rule": "문서 전체에서 전원 계통, main source, power generation source 관련 표현을 찾아 대표값으로 정규화한다.",
        "exceptions": "비상전원(emergency source)은 주전원으로 간주하지 않는다.",
        "tacit_knowledge": "고객 주문서에 명시 없더라도 사양문서에 shaft generator가 명시되면 주전원 구성 후보로 포함한다.",
        "output_format": "ENUM",
        "required_yn": True,
        "multi_product_yn": False,
        "active_yn": True,
        "updated_at": datetime(2025, 2, 1, 10, 0, 0, tzinfo=UTC),
        "author": "admin",
    },
    {
        "company_code": "HDHI",
        "company_name": "HD현대중공업",
        "dept_code": "A",
        "dept_name": "조선 전장설계",
        "team_code": "A01",
        "team_name": "선박전장기본설계팀",
        "classification_name": "설계 대상 유형",
        "classification_code": "DESIGN_CONTEXT",
        "classification_value_name": "선박 전장설계 공통",
        "classification_value_code": "SHIP_ELEC_COMMON",
        "field_name": "System Voltage",
        "field_code": "SYSTEM_VOLTAGE",
        "description": "주 배전 계통 정격 전압",
        "definition": "전장설계에서 기준이 되는 시스템 정격 전압",
        "unit": "V",
        "synonyms": "정격전압, 계통전압, 배전전압",
        "priority_docs": "고객 사양문서 > 국제 표준 > 일반 사양문서",
        "extraction_rule": "주배전반, distribution system, rated voltage와 함께 등장하는 값을 우선 추출한다.",
        "exceptions": "제어전원(24VDC, 110VDC)은 system voltage와 구분한다.",
        "tacit_knowledge": "440V, 690V 등 선박 표준 계통값은 문맥상 주배전반 관련 기술이면 우선 채택한다.",
        "output_format": "NUMBER",
        "required_yn": True,
        "multi_product_yn": False,
        "active_yn": True,
        "updated_at": datetime(2025, 2, 1, 10, 0, 0, tzinfo=UTC),
        "author": "admin",
    },
    {
        "company_code": "HDE",
        "company_name": "HD현대일렉트릭",
        "dept_code": "B",
        "dept_name": "전력기기 회전기설계",
        "team_code": "B01",
        "team_name": "회전기설계1팀",
        "classification_name": "설계 대상 유형",
        "classification_code": "EQUIPMENT_TYPE",
        "classification_value_name": "발전기",
        "classification_value_code": "GENERATOR",
        "field_name": "Rated Output",
        "field_code": "RATED_OUTPUT",
        "description": "발전기 정격 출력",
        "definition": "발전기 운전 조건에서 보장되는 정격 출력",
        "unit": "kW",
        "synonyms": "정격출력, output, rated power",
        "priority_docs": "고객 주문서 > 고객 사양문서 > 일반 사양문서",
        "extraction_rule": "equipment type이 발전기로 판별된 경우에만 적용한다. rated output, generator output, continuous rating 표현을 우선 참조한다.",
        "exceptions": "motor output 또는 drive rating은 제외한다.",
        "tacit_knowledge": "kVA로만 표기된 경우 역률 정보가 있으면 kW로 환산 가능하나, 원문값도 별도 보관하는 것이 좋다.",
        "output_format": "NUMBER",
        "required_yn": True,
        "multi_product_yn": False,
        "active_yn": True,
        "updated_at": datetime(2025, 2, 1, 10, 10, 0, tzinfo=UTC),
        "author": "admin",
    },
    {
        "company_code": "HDE",
        "company_name": "HD현대일렉트릭",
        "dept_code": "B",
        "dept_name": "전력기기 회전기설계",
        "team_code": "B01",
        "team_name": "회전기설계1팀",
        "classification_name": "설계 대상 유형",
        "classification_code": "EQUIPMENT_TYPE",
        "classification_value_name": "전동기",
        "classification_value_code": "MOTOR",
        "field_name": "Starting Method",
        "field_code": "STARTING_METHOD",
        "description": "전동기 기동 방식",
        "definition": "전동기 운전 개시 시 적용되는 기동 방식",
        "unit": None,
        "synonyms": "기동방식, starting method, starter type",
        "priority_docs": "고객 사양문서 > 고객 주문서 > 사내 설계 규정",
        "extraction_rule": "equipment type이 전동기로 판별된 경우에만 적용한다. DOL, VFD, soft starter, reactor start 등의 표현을 정규화한다.",
        "exceptions": "발전기 여자방식은 기동방식으로 처리하지 않는다.",
        "tacit_knowledge": "인버터 구동 문맥이면 VFD로 정규화한다.",
        "output_format": "ENUM",
        "required_yn": False,
        "multi_product_yn": False,
        "active_yn": True,
        "updated_at": datetime(2025, 2, 1, 10, 10, 0, tzinfo=UTC),
        "author": "admin",
    },
    {
        "company_code": "HDE",
        "company_name": "HD현대일렉트릭",
        "dept_code": "C",
        "dept_name": "전력기기 고압차단기설계",
        "team_code": "C01",
        "team_name": "고압차단기설계팀",
        "classification_name": "설계 대상 유형",
        "classification_code": "SWITCHGEAR_TYPE",
        "classification_value_name": "145kV GIS",
        "classification_value_code": "HV_GIS_145KV",
        "field_name": "Rated Short-Time Withstand Current",
        "field_code": "RSTWC",
        "description": "정격 단시간 내전류",
        "definition": "규정된 시간 동안 설비가 견딜 수 있는 정격 전류",
        "unit": "kA",
        "synonyms": "short-time withstand current, 내전류, 1sec current, 3sec current",
        "priority_docs": "고객 사양문서 > 국제 표준 > 일반 사양문서",
        "extraction_rule": "switchgear type이 GIS이고 nominal system voltage가 145kV일 때 적용한다. 표, 사양표, rating section의 값을 우선 추출한다.",
        "exceptions": "peak withstand current와 혼동하지 않는다.",
        "tacit_knowledge": "보통 1s 또는 3s 기준 시간이 함께 따라오므로 시간 기준도 별도 저장하는 것이 바람직하다.",
        "output_format": "NUMBER",
        "required_yn": True,
        "multi_product_yn": False,
        "active_yn": True,
        "updated_at": datetime(2025, 2, 1, 10, 20, 0, tzinfo=UTC),
        "author": "admin",
    },
    {
        "company_code": "HDE",
        "company_name": "HD현대일렉트릭",
        "dept_code": "C",
        "dept_name": "전력기기 고압차단기설계",
        "team_code": "C01",
        "team_name": "고압차단기설계팀",
        "classification_name": "설계 대상 유형",
        "classification_code": "SWITCHGEAR_TYPE",
        "classification_value_name": "132kV GIS",
        "classification_value_code": "HV_GIS_132KV",
        "field_name": "Rated Lightning Impulse Withstand Voltage",
        "field_code": "BIL",
        "description": "정격 뇌임펄스 내전압",
        "definition": "표준 뇌임펄스 파형에 대해 설비가 견딜 수 있는 정격 절연수준",
        "unit": "kV",
        "synonyms": "BIL, LIWV, lightning impulse withstand voltage",
        "priority_docs": "국제 표준 > 고객 사양문서 > 일반 사양문서",
        "extraction_rule": "switchgear type과 nominal voltage 조합이 GIS 132kV로 판별된 경우 우선 적용한다.",
        "exceptions": "power frequency withstand voltage와 구분한다.",
        "tacit_knowledge": "절연레벨은 표준 등급값으로 관리되므로 자유서술보다 표준값 매핑이 우선이다.",
        "output_format": "NUMBER",
        "required_yn": True,
        "multi_product_yn": False,
        "active_yn": True,
        "updated_at": datetime(2025, 2, 1, 10, 20, 0, tzinfo=UTC),
        "author": "admin",
    },
    {
        "company_code": "HDE",
        "company_name": "HD현대일렉트릭",
        "dept_code": "D",
        "dept_name": "전력기기 변압기설계",
        "team_code": "D01",
        "team_name": "변압기기본설계팀",
        "classification_name": "설계 대상 유형",
        "classification_code": "PRODUCT_TYPE",
        "classification_value_name": "주변압기",
        "classification_value_code": "MAIN_TRANSFORMER",
        "field_name": "Rated Capacity",
        "field_code": "RATED_CAPACITY",
        "description": "변압기 정격 용량",
        "definition": "개별 변압기 제품에 대해 지정된 정격 용량",
        "unit": "MVA",
        "synonyms": "정격용량, transformer rating, rated capacity",
        "priority_docs": "고객 주문서 > 고객 사양문서 > 일반 사양문서",
        "extraction_rule": "프로젝트 문서에서 개별 제품 식별자(tag, equipment name, transformer no.)를 먼저 찾고, 해당 제품 문맥에서 정격 용량을 추출한다.",
        "exceptions": "프로젝트 총괄 용량과 개별 제품 용량을 혼동하지 않는다.",
        "tacit_knowledge": "TR-1, Main TR, GTU Transformer처럼 동일 제품의 다양한 호칭을 제품별로 클러스터링해야 한다.",
        "output_format": "NUMBER",
        "required_yn": True,
        "multi_product_yn": True,
        "active_yn": True,
        "updated_at": datetime(2025, 2, 1, 10, 30, 0, tzinfo=UTC),
        "author": "admin",
    },
    {
        "company_code": "HDE",
        "company_name": "HD현대일렉트릭",
        "dept_code": "D",
        "dept_name": "전력기기 변압기설계",
        "team_code": "D01",
        "team_name": "변압기기본설계팀",
        "classification_name": "설계 대상 유형",
        "classification_code": "PRODUCT_TYPE",
        "classification_value_name": "보조변압기",
        "classification_value_code": "AUX_TRANSFORMER",
        "field_name": "Vector Group",
        "field_code": "VECTOR_GROUP",
        "description": "변압기 결선군",
        "definition": "변압기 권선 결선 방식과 위상 변위를 나타내는 그룹",
        "unit": None,
        "synonyms": "결선군, vector group, winding connection",
        "priority_docs": "고객 사양문서 > 사내 설계 규정 > 일반 사양문서",
        "extraction_rule": "개별 보조변압기 제품 문맥에서 Dyn11, YNd1 등 표준 결선군 코드를 추출한다.",
        "exceptions": "주회로 결선 설명 문장과 결선군 코드를 혼동하지 않는다.",
        "tacit_knowledge": "결선군은 자유서술보다 IEC 표기 형식으로 정규화해야 후속 설계 자동화에 유리하다.",
        "output_format": "STRING",
        "required_yn": False,
        "multi_product_yn": True,
        "active_yn": True,
        "updated_at": datetime(2025, 2, 1, 10, 30, 0, tzinfo=UTC),
        "author": "admin",
    },
]

_FUPSHEET_PROMPT_JSON = Path("/home/a524405/doc2spec/sample_data/고차/fupsheet_prompt.json")
_ROTATING_PROMPT_DIR = Path("/home/a524405/doc2spec/sample_data/회전")


def bootstrap_database(session_factory) -> None:
    """테이블 생성 및 샘플 데이터 적재."""
    engine = session_factory.kw["bind"]
    Base.metadata.create_all(bind=engine)
    with session_factory() as session:
        _seed_code_master(session)
        _seed_org_units(session)
        _seed_rule_data(session)
        _seed_hcb_prompt_assets(session)
        _seed_rotating_prompt_assets(session)
        session.commit()


def _seed_code_master(session: Session) -> None:
    existing = {
        (row.code_type, row.code)
        for row in session.scalars(select(CodeMasterModel)).all()
    }
    rows = []
    for company_code, company_name, dept_code, dept_name, team_code, team_name in _ORG_UNITS:
        entries = [
            ("COMPANY", company_code, company_name, None),
            ("DEPARTMENT", dept_code, dept_name, company_code),
            ("TEAM", team_code, team_name, dept_code),
        ]
        for code_type, code, name, parent_code in entries:
            if (code_type, code) in existing:
                continue
            rows.append(
                CodeMasterModel(
                    code_type=code_type,
                    code=code,
                    name=name,
                    parent_code=parent_code,
                    description=name,
                    active_yn=True,
                )
            )
            existing.add((code_type, code))
    session.add_all(rows)


def _seed_org_units(session: Session) -> None:
    existing = {
        (row.company_code, row.dept_code, row.team_code)
        for row in session.scalars(select(OrgUnitModel)).all()
    }
    rows = []
    for company_code, company_name, dept_code, dept_name, team_code, team_name in _ORG_UNITS:
        key = (company_code, dept_code, team_code)
        if key in existing:
            continue
        rows.append(
            OrgUnitModel(
                company_code=company_code,
                company_name=company_name,
                dept_code=dept_code,
                dept_name=dept_name,
                team_code=team_code,
                team_name=team_name,
                active_yn=True,
            )
        )
    session.add_all(rows)
    session.flush()


def _seed_rule_data(session: Session) -> None:
    org_map = {
        (row.company_code, row.dept_code, row.team_code): row
        for row in session.scalars(select(OrgUnitModel)).all()
    }
    schema_map: dict[tuple[int, str], ClassificationSchemaModel] = {
        (row.org_unit_id, row.classification_code): row
        for row in session.scalars(select(ClassificationSchemaModel)).all()
    }
    value_map: dict[tuple[int, str], ClassificationValueModel] = {
        (row.classification_schema_id, row.value_code): row
        for row in session.scalars(select(ClassificationValueModel)).all()
    }
    field_map: dict[tuple[int, str], FieldDefinitionModel] = {
        (row.org_unit_id, row.field_code): row
        for row in session.scalars(select(FieldDefinitionModel)).all()
    }

    for row in _FIELD_RULE_ROWS:
        org = org_map[(row["company_code"], row["dept_code"], row["team_code"])]
        schema_key = (org.id, row["classification_code"])
        schema = schema_map.get(schema_key)
        if schema is None:
            schema = ClassificationSchemaModel(
                org_unit_id=org.id,
                classification_name=row["classification_name"],
                classification_code=row["classification_code"],
                description=row["classification_name"],
                multi_product_yn=row["multi_product_yn"],
                active_yn=row["active_yn"],
            )
            session.add(schema)
            session.flush()
            schema_map[schema_key] = schema

        value_key = (schema.id, row["classification_value_code"])
        value = value_map.get(value_key)
        if value is None:
            value = ClassificationValueModel(
                classification_schema_id=schema.id,
                value_code=row["classification_value_code"],
                value_name=row["classification_value_name"],
                description=row["classification_value_name"],
                active_yn=row["active_yn"],
            )
            session.add(value)
            session.flush()
            value_map[value_key] = value

        field_key = (org.id, row["field_code"])
        field = field_map.get(field_key)
        if field is None:
            field = FieldDefinitionModel(
                org_unit_id=org.id,
                field_code=row["field_code"],
                field_name=row["field_name"],
                description=row["description"],
                definition=row["definition"],
                unit=row["unit"],
                output_format=row["output_format"],
                required_yn=row["required_yn"],
                multi_product_yn=row["multi_product_yn"],
                active_yn=row["active_yn"],
                created_by=row["author"],
                updated_at=row["updated_at"],
            )
            session.add(field)
            session.flush()
            field_map[field_key] = field

        rule_exists = session.scalar(
            select(FieldRuleModel).where(
                FieldRuleModel.field_id == field.id,
                FieldRuleModel.classification_schema_id == schema.id,
                FieldRuleModel.classification_value_id == value.id,
            )
        )
        if rule_exists is None:
            session.add(
                FieldRuleModel(
                    field_id=field.id,
                    classification_schema_id=schema.id,
                    classification_value_id=value.id,
                    synonyms=row["synonyms"],
                    priority_docs=row["priority_docs"],
                    extraction_rule=row["extraction_rule"],
                    exceptions=row["exceptions"],
                    tacit_knowledge=row["tacit_knowledge"],
                    priority_order=1,
                    active_yn=row["active_yn"],
                )
            )


def _seed_hcb_prompt_assets(session: Session) -> None:
    if not _FUPSHEET_PROMPT_JSON.exists():
        return
    prompt_templates, keyword_fields = load_fupsheet_prompt_bundle(str(_FUPSHEET_PROMPT_JSON))
    org = session.scalar(
        select(OrgUnitModel).where(
            OrgUnitModel.company_code == "HDE",
            OrgUnitModel.dept_code == "C",
            OrgUnitModel.team_code == "C01",
        )
    )
    if org is None:
        return
    schema = session.scalar(
        select(ClassificationSchemaModel).where(
            ClassificationSchemaModel.org_unit_id == org.id,
            ClassificationSchemaModel.classification_code == "SWITCHGEAR_TYPE",
        )
    )
    if schema is None:
        schema = ClassificationSchemaModel(
            org_unit_id=org.id,
            classification_name="설계 대상 유형",
            classification_code="SWITCHGEAR_TYPE",
            description="문서에서 SwitchgearType을 동적으로 판별한다.",
            multi_product_yn=True,
            active_yn=True,
        )
        session.add(schema)
        session.flush()

    existing_prompts = {
        (row.subject, row.version)
        for row in session.scalars(
            select(PromptTemplateModel).where(PromptTemplateModel.org_unit_id == org.id)
        ).all()
    }
    for prompt in prompt_templates:
        key = (prompt.subject, prompt.version)
        if key in existing_prompts:
            continue
        session.add(
            PromptTemplateModel(
                org_unit_id=org.id,
                subject=prompt.subject,
                prompt_text=prompt.prompt_text,
                prompt_type=prompt.prompt_type,
                stage=prompt.stage,
                group_code=prompt.group_code,
                version=prompt.version,
                author=prompt.author,
                active_yn=True,
                updated_at=datetime(2026, 4, 13, 0, 0, 0, tzinfo=UTC),
            )
        )
        existing_prompts.add(key)

    existing_fields = {
        row.field_code: row
        for row in session.scalars(
            select(FieldDefinitionModel).where(FieldDefinitionModel.org_unit_id == org.id)
        ).all()
    }
    for field in keyword_fields:
        field_row = existing_fields.get(field.field_code)
        if field_row is None:
            field_row = FieldDefinitionModel(
                org_unit_id=org.id,
                field_code=field.field_code,
                field_name=field.field_name,
                description=field.description,
                definition=field.definition,
                unit=field.unit,
                output_format=field.output_format,
                required_yn=field.required_yn,
                multi_product_yn=field.multi_product_yn,
                active_yn=True,
                created_by="sample_data",
                updated_at=datetime(2026, 4, 13, 0, 0, 0, tzinfo=UTC),
            )
            session.add(field_row)
            session.flush()
            existing_fields[field.field_code] = field_row
        metadata = session.get(FieldPromptMetadataModel, field_row.id)
        if metadata is None:
            session.add(
                FieldPromptMetadataModel(
                    field_id=field_row.id,
                    serial_number=field.serial_number,
                    category_name=field.category_name,
                    prompt_group=field.prompt_group,
                    source_prompt_subject=field.source_prompt_subject,
                    output_order=field.output_order,
                )
            )
        rule_exists = session.scalar(
            select(FieldRuleModel).where(
                FieldRuleModel.field_id == field_row.id,
                FieldRuleModel.classification_schema_id == schema.id,
                FieldRuleModel.classification_value_id.is_(None),
            )
        )
        if rule_exists is None:
            session.add(
                FieldRuleModel(
                    field_id=field_row.id,
                    classification_schema_id=schema.id,
                    classification_value_id=None,
                    synonyms=field.synonyms,
                    priority_docs=field.priority_docs,
                    extraction_rule=field.extraction_rule or "현업 Extraction Logic 미입력",
                    exceptions=field.exceptions,
                    tacit_knowledge=field.tacit_knowledge,
                    priority_order=field.output_order,
                    active_yn=True,
                )
            )


def _seed_rotating_prompt_assets(session: Session) -> None:
    if not _ROTATING_PROMPT_DIR.exists():
        return
    prompt_templates, keyword_fields = load_rotating_prompt_bundle(str(_ROTATING_PROMPT_DIR))
    org = session.scalar(
        select(OrgUnitModel).where(
            OrgUnitModel.company_code == "HDE",
            OrgUnitModel.dept_code == "B",
            OrgUnitModel.team_code == "B01",
        )
    )
    if org is None:
        return
    schema = session.scalar(
        select(ClassificationSchemaModel).where(
            ClassificationSchemaModel.org_unit_id == org.id,
            ClassificationSchemaModel.classification_code == "EQUIPMENT_TYPE",
        )
    )
    if schema is None:
        schema = ClassificationSchemaModel(
            org_unit_id=org.id,
            classification_name="설비 유형",
            classification_code="EQUIPMENT_TYPE",
            description="문서에서 motor/generator/alternator 유형과 세부 타입을 판별한다.",
            multi_product_yn=True,
            active_yn=True,
        )
        session.add(schema)
        session.flush()

    existing_values = {
        value.value_code: value
        for value in session.scalars(
            select(ClassificationValueModel).where(
                ClassificationValueModel.classification_schema_id == schema.id
            )
        ).all()
    }
    for code, name in [
        ("GENERATOR", "발전기"),
        ("ALTERNATOR", "교류발전기"),
        ("MOTOR", "전동기"),
        ("UNKNOWN", "미확인"),
    ]:
        if code not in existing_values:
            row = ClassificationValueModel(
                classification_schema_id=schema.id,
                value_code=code,
                value_name=name,
                description=None,
                active_yn=True,
            )
            session.add(row)
            session.flush()
            existing_values[code] = row

    existing_prompts = {
        (row.subject, row.version)
        for row in session.scalars(
            select(PromptTemplateModel).where(PromptTemplateModel.org_unit_id == org.id)
        ).all()
    }
    for prompt in prompt_templates:
        key = (prompt.subject, prompt.version)
        if key in existing_prompts:
            continue
        session.add(
            PromptTemplateModel(
                org_unit_id=org.id,
                subject=prompt.subject,
                prompt_text=prompt.prompt_text,
                prompt_type=prompt.prompt_type,
                stage=prompt.stage,
                group_code=prompt.group_code,
                version=prompt.version,
                author=prompt.author,
                active_yn=True,
                updated_at=datetime(2026, 4, 13, 0, 0, 0, tzinfo=UTC),
            )
        )
        existing_prompts.add(key)

    existing_fields = {
        row.field_code: row
        for row in session.scalars(
            select(FieldDefinitionModel).where(FieldDefinitionModel.org_unit_id == org.id)
        ).all()
    }
    for field in keyword_fields:
        field_row = existing_fields.get(field.field_code)
        if field_row is None:
            field_row = FieldDefinitionModel(
                org_unit_id=org.id,
                field_code=field.field_code,
                field_name=field.field_name,
                description=field.description,
                definition=field.definition,
                unit=field.unit,
                output_format=field.output_format,
                required_yn=field.required_yn,
                multi_product_yn=field.multi_product_yn,
                active_yn=True,
                created_by="sample_data",
                updated_at=datetime(2026, 4, 13, 0, 0, 0, tzinfo=UTC),
            )
            session.add(field_row)
            session.flush()
            existing_fields[field.field_code] = field_row

        metadata = session.get(FieldPromptMetadataModel, field_row.id)
        if metadata is None:
            session.add(
                FieldPromptMetadataModel(
                    field_id=field_row.id,
                    serial_number=field.serial_number,
                    category_name=field.category_name,
                    prompt_group=field.prompt_group,
                    source_prompt_subject=field.source_prompt_subject,
                    output_order=field.output_order,
                )
            )

        value_row = existing_values.get(field.classification_value_code or "UNKNOWN")
        rule_exists = session.scalar(
            select(FieldRuleModel).where(
                FieldRuleModel.field_id == field_row.id,
                FieldRuleModel.classification_schema_id == schema.id,
                FieldRuleModel.classification_value_id == (value_row.id if value_row else None),
            )
        )
        if rule_exists is None:
            session.add(
                FieldRuleModel(
                    field_id=field_row.id,
                    classification_schema_id=schema.id,
                    classification_value_id=value_row.id if value_row else None,
                    synonyms=field.synonyms,
                    priority_docs=field.priority_docs,
                    extraction_rule=field.extraction_rule or "현업 Extraction Logic 미입력",
                    exceptions=field.exceptions,
                    tacit_knowledge=field.tacit_knowledge,
                    priority_order=field.output_order,
                    active_yn=True,
                )
            )
