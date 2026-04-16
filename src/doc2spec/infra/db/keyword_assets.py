from __future__ import annotations

import json
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font


_SERIAL_LINE_RE = re.compile(r"^#\s*([A-Z]-\d+)\s*$")
_ROTATING_HEADER_RE = re.compile(
    r"^#\s*(?:(?P<serial>[A-Z]{1,4}\d+(?:_\d+)*)\s+)?(?P<field_name>.+?)\s*\((?P<field_code>[A-Za-z0-9_]+)\)\s*$"
)


@dataclass(slots=True)
class PromptTemplateSeed:
    subject: str
    prompt_text: str
    prompt_type: str
    stage: str
    group_code: str | None
    version: int | None
    author: str | None


@dataclass(slots=True)
class KeywordFieldSeed:
    serial_number: str
    field_code: str
    category_name: str
    field_name: str
    description: str
    definition: str
    extraction_rule: str
    prompt_group: str
    source_prompt_subject: str
    output_order: int
    classification_value_code: str | None = None
    classification_value_name: str | None = None
    output_format: str = "STRING"
    unit: str | None = None
    required_yn: bool = False
    multi_product_yn: bool = True
    synonyms: str | None = None
    priority_docs: str | None = None
    exceptions: str | None = None
    tacit_knowledge: str | None = None

    @property
    def class_type_value_code(self) -> str | None:
        return self.classification_value_code

    @property
    def class_type_value_name(self) -> str | None:
        return self.classification_value_name

    @property
    def spec_code(self) -> str:
        return self.field_code

    @property
    def spec_name(self) -> str:
        return self.field_name

    @property
    def spec_category(self) -> str:
        return self.category_name

    @property
    def spec_description(self) -> str:
        return self.description

    @property
    def spec_definition(self) -> str:
        return self.definition


@dataclass(slots=True)
class ClassificationSchemaSeed:
    classification_name: str
    classification_code: str
    multi_product_yn: bool
    description: str

    @property
    def class_type_name(self) -> str:
        return self.classification_name

    @property
    def class_type_code(self) -> str:
        return self.classification_code


@dataclass(slots=True)
class KeywordWorkbookBundle:
    company_name: str
    department_name: str
    team_name: str
    classification_schema: ClassificationSchemaSeed
    prompt_templates: list[PromptTemplateSeed]
    keyword_fields: list[KeywordFieldSeed]


_SCHEMA_HEADER_ALIASES = {
    "company_name": ("company_name",),
    "department_name": ("department_name",),
    "team_name": ("team_name",),
    "classification_name": ("classification_name", "class_type_name"),
    "classification_code": ("classification_code", "class_type_code"),
    "multi_product_yn": ("multi_product_yn",),
    "description": ("description",),
}

_KEYWORD_HEADER_ALIASES = {
    "company_name": ("company_name",),
    "department_name": ("department_name",),
    "team_name": ("team_name",),
    "classification_code": ("classification_code", "class_type_code"),
    "classification_value_code": ("classification_value_code", "class_type_value_code"),
    "classification_value_name": ("classification_value_name", "class_type_value_name"),
    "prompt_group": ("prompt_group",),
    "serial_number": ("serial_number",),
    "field_code": ("field_code", "spec_code"),
    "category_name": ("category_name", "category", "spec_category"),
    "field_name": ("field_name", "spec_name"),
    "description": ("description", "spec_description"),
    "definition": ("definition", "spec_definition"),
    "output_format": ("output_format",),
    "unit": ("unit",),
    "required_yn": ("required_yn",),
    "multi_product_yn": ("multi_product_yn",),
    "priority_docs": ("priority_docs",),
    "synonyms": ("synonyms",),
    "extraction_rule": ("extraction_rule",),
    "exceptions": ("exceptions",),
    "tacit_knowledge": ("tacit_knowledge",),
    "source_prompt_subject": ("source_prompt_subject",),
    "output_order": ("output_order",),
}


def load_fupsheet_prompt_bundle(prompt_json_path: str) -> tuple[list[PromptTemplateSeed], list[KeywordFieldSeed]]:
    """현업이 제공한 fupsheet_prompt.json을 읽어 프롬프트/키워드 구조로 변환한다."""
    rows = json.loads(Path(prompt_json_path).read_text(encoding="utf-8"))
    prompt_templates: list[PromptTemplateSeed] = []
    keyword_fields: list[KeywordFieldSeed] = []
    output_order = 1
    for row in rows:
        subject = row["subject"]
        prompt_text = str(row["text"]).strip()
        prompt_templates.append(
            PromptTemplateSeed(
                subject=subject,
                prompt_text=prompt_text,
                prompt_type=row.get("type", "user"),
                stage=_infer_prompt_stage(subject),
                group_code=_infer_group_code(subject),
                version=row.get("version"),
                author=row.get("author"),
            )
        )
        if subject.startswith("description_prompt_"):
            prompt_group = _infer_group_code(subject) or "COMMON"
            for field in _parse_keyword_blocks(
                text=prompt_text,
                prompt_group=prompt_group,
                source_prompt_subject=subject,
                start_order=output_order,
            ):
                keyword_fields.append(field)
            output_order += len([field for field in keyword_fields if field.prompt_group == prompt_group])
    return prompt_templates, keyword_fields


def load_rotating_prompt_bundle(prompt_dir: str) -> tuple[list[PromptTemplateSeed], list[KeywordFieldSeed]]:
    """회전기 설계부 프롬프트 자산을 읽어 DB 적재 구조로 변환한다."""
    base = Path(prompt_dir)
    classification_system = (base / "system_prompt_1.txt").read_text(encoding="utf-8").strip()
    classification_user = (base / "user_prompt_1.txt").read_text(encoding="utf-8").strip()
    detail_system = (base / "system_prompt_2.txt").read_text(encoding="utf-8").strip()
    generator_prompt = (base / "user_prompt_2_gen.txt").read_text(encoding="utf-8").strip()
    motor_prompt = (base / "user_prompt_2_ele.txt").read_text(encoding="utf-8").strip()

    generator_instruction, generator_fields = _parse_rotating_detail_prompt(
        text=generator_prompt,
        classification_value_code="GENERATOR",
        classification_value_name="발전기",
        source_prompt_subject="rotating_detail_instruction_generator",
    )
    alternator_instruction = generator_instruction
    alternator_fields = [
        KeywordFieldSeed(
            serial_number=field.serial_number,
            field_code=f"{field.field_code}_ALT",
            field_name=field.field_name,
            category_name=field.category_name,
            description=field.description,
            definition=field.definition,
            extraction_rule=field.extraction_rule,
            prompt_group=field.prompt_group,
            source_prompt_subject="rotating_detail_instruction_alternator",
            output_order=field.output_order,
            classification_value_code="ALTERNATOR",
            classification_value_name="교류발전기",
            output_format=field.output_format,
            unit=field.unit,
            required_yn=field.required_yn,
            multi_product_yn=field.multi_product_yn,
            synonyms=field.synonyms,
            priority_docs=field.priority_docs,
            exceptions=field.exceptions,
            tacit_knowledge=field.tacit_knowledge,
        )
        for field in generator_fields
    ]
    motor_instruction, motor_fields = _parse_rotating_detail_prompt(
        text=motor_prompt,
        classification_value_code="MOTOR",
        classification_value_name="전동기",
        source_prompt_subject="rotating_detail_instruction_motor",
    )

    prompt_templates = [
        PromptTemplateSeed(
            subject="rotating_classification_system",
            prompt_text=classification_system,
            prompt_type="system",
            stage="classification_system",
            group_code=None,
            version=1,
            author="sample_data",
        ),
        PromptTemplateSeed(
            subject="rotating_classification_user",
            prompt_text=classification_user,
            prompt_type="user",
            stage="classification",
            group_code=None,
            version=1,
            author="sample_data",
        ),
        PromptTemplateSeed(
            subject="rotating_detail_system",
            prompt_text=detail_system,
            prompt_type="system",
            stage="detail_system",
            group_code=None,
            version=1,
            author="sample_data",
        ),
        PromptTemplateSeed(
            subject="rotating_detail_instruction_generator",
            prompt_text=generator_instruction,
            prompt_type="user",
            stage="detail_instruction",
            group_code="GENERATOR",
            version=1,
            author="sample_data",
        ),
        PromptTemplateSeed(
            subject="rotating_detail_instruction_alternator",
            prompt_text=alternator_instruction,
            prompt_type="user",
            stage="detail_instruction",
            group_code="ALTERNATOR",
            version=1,
            author="sample_data",
        ),
        PromptTemplateSeed(
            subject="rotating_detail_instruction_motor",
            prompt_text=motor_instruction,
            prompt_type="user",
            stage="detail_instruction",
            group_code="MOTOR",
            version=1,
            author="sample_data",
        ),
    ]
    keyword_fields = generator_fields + alternator_fields + motor_fields
    return prompt_templates, keyword_fields


def export_keyword_workbook(
    output_path: str,
    prompt_templates: Iterable[PromptTemplateSeed],
    keyword_fields: Iterable[KeywordFieldSeed],
    *,
    company_name: str,
    department_name: str,
    team_name: str,
    classification_code: str,
    source_prompt_text_path: str,
) -> Path:
    """현업 입력용 엑셀 템플릿을 생성한다."""
    workbook = Workbook()
    guide = workbook.active
    guide.title = "작성가이드"
    _populate_guide_sheet(
        guide,
        company_name=company_name,
        department_name=department_name,
        team_name=team_name,
        classification_code=classification_code,
        source_prompt_text_path=source_prompt_text_path,
    )

    prompt_sheet = workbook.create_sheet("팀프롬프트")
    _populate_prompt_sheet(prompt_sheet, prompt_templates)

    schema_sheet = workbook.create_sheet("분류스키마")
    _populate_schema_sheet(
        schema_sheet,
        company_name=company_name,
        department_name=department_name,
        team_name=team_name,
        classification_code=classification_code,
    )

    keyword_sheet = workbook.create_sheet("키워드정의")
    _populate_keyword_sheet(
        keyword_sheet,
        company_name=company_name,
        department_name=department_name,
        team_name=team_name,
        classification_code=classification_code,
        keyword_fields=keyword_fields,
    )

    raw_sheet = workbook.create_sheet("원본프롬프트")
    _populate_raw_prompt_sheet(raw_sheet, prompt_templates)

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(target)
    return target


def load_keyword_workbook(source: str | bytes) -> KeywordWorkbookBundle:
    """현업 작성 엑셀을 읽어 DB 적재용 구조로 변환한다."""
    workbook = _load_workbook(source)
    schema_sheet = workbook["분류스키마"]
    keyword_sheet = workbook["키워드정의"]
    prompt_sheet = _resolve_prompt_sheet(workbook)

    schema_rows = _sheet_to_dicts(schema_sheet)
    keyword_rows = _sheet_to_dicts(keyword_sheet)
    prompt_rows = _sheet_to_dicts(prompt_sheet)

    if not schema_rows:
        raise ValueError("분류스키마 시트에 최소 1개 행이 필요하다.")
    schema_row = _normalize_row(schema_rows[0], _SCHEMA_HEADER_ALIASES)
    if not keyword_rows:
        raise ValueError("키워드정의 시트에 최소 1개 행이 필요하다.")

    prompt_templates = [
        PromptTemplateSeed(
            subject=str(row["subject"]).strip(),
            prompt_text=str(row["prompt_text"]).strip(),
            prompt_type=str(row["prompt_type"]).strip(),
            stage=str(row["stage"]).strip(),
            group_code=_none_if_blank(row.get("group_code")),
            version=_int_if_present(row.get("version")),
            author=_none_if_blank(row.get("author")),
        )
        for row in prompt_rows
        if str(row.get("subject", "")).strip()
    ]
    keyword_fields = [
        KeywordFieldSeed(
            serial_number=str(row["serial_number"]).strip(),
            field_code=str(row["field_code"]).strip(),
            category_name=str(row["category_name"]).strip(),
            field_name=str(row["field_name"]).strip(),
            description=str(row["description"]).strip(),
            definition=str(row["definition"]).strip(),
            extraction_rule=str(row["extraction_rule"]).strip(),
            prompt_group=str(row["prompt_group"]).strip(),
            source_prompt_subject=str(row["source_prompt_subject"]).strip(),
            output_order=int(row["output_order"]),
            classification_value_code=_none_if_blank(row.get("classification_value_code")),
            classification_value_name=_none_if_blank(row.get("classification_value_name")),
            output_format=str(row.get("output_format") or "STRING").strip(),
            unit=_none_if_blank(row.get("unit")),
            required_yn=_bool_from_cell(row.get("required_yn")),
            multi_product_yn=_bool_from_cell(row.get("multi_product_yn"), default=True),
            synonyms=_none_if_blank(row.get("synonyms")),
            priority_docs=_none_if_blank(row.get("priority_docs")),
            exceptions=_none_if_blank(row.get("exceptions")),
            tacit_knowledge=_none_if_blank(row.get("tacit_knowledge")),
        )
        for row in (
            _normalize_row(raw_row, _KEYWORD_HEADER_ALIASES)
            for raw_row in keyword_rows
        )
        if str(row.get("field_code", "")).strip()
    ]
    return KeywordWorkbookBundle(
        company_name=str(schema_row["company_name"]).strip(),
        department_name=str(schema_row["department_name"]).strip(),
        team_name=str(schema_row["team_name"]).strip(),
        classification_schema=ClassificationSchemaSeed(
            classification_name=str(schema_row["classification_name"]).strip(),
            classification_code=str(schema_row["classification_code"]).strip(),
            multi_product_yn=_bool_from_cell(schema_row.get("multi_product_yn"), default=False),
            description=str(schema_row.get("description") or "").strip(),
        ),
        prompt_templates=prompt_templates,
        keyword_fields=keyword_fields,
    )


def _infer_prompt_stage(subject: str) -> str:
    if subject == "classification_system_prompt":
        return "classification_system"
    if subject == "detail_system_prompt":
        return "detail_system"
    if subject == "sys_prompt":
        return "system"
    if subject == "switchgeartype_prompt":
        return "classification"
    if subject == "instruction_prompt":
        return "detail_instruction"
    if subject == "format_prompt":
        return "detail_format"
    if subject.startswith("description_prompt_"):
        return "detail_group"
    return "general"


def _infer_group_code(subject: str) -> str | None:
    if not subject.startswith("description_prompt_"):
        return None
    return subject.removeprefix("description_prompt_")


def _parse_keyword_blocks(
    text: str,
    *,
    prompt_group: str,
    source_prompt_subject: str,
    start_order: int,
) -> list[KeywordFieldSeed]:
    lines = [line.rstrip() for line in text.splitlines()]
    serial_indexes = [index for index, line in enumerate(lines) if _SERIAL_LINE_RE.match(line.strip())]
    fields: list[KeywordFieldSeed] = []
    for offset, start in enumerate(serial_indexes):
        end = serial_indexes[offset + 1] if offset + 1 < len(serial_indexes) else len(lines)
        block = [line.strip() for line in lines[start:end] if line.strip()]
        serial_match = _SERIAL_LINE_RE.match(block[0])
        if serial_match is None:
            continue
        serial_number = serial_match.group(1)
        header_values = [_strip_hash(line) for line in block[1:] if line.startswith("#")]
        if len(header_values) < 3:
            continue
        category_name = header_values[0]
        field_name = header_values[1]
        description = header_values[2].strip('"')
        logic_index = next(
            (index for index, value in enumerate(block) if value.startswith("# AI Extraction Logic")),
            None,
        )
        extraction_lines = block[logic_index + 1 :] if logic_index is not None else []
        extraction_rule = "\n".join(extraction_lines).strip()
        fields.append(
            KeywordFieldSeed(
                serial_number=serial_number,
                field_code=_normalize_field_code(serial_number),
                category_name=category_name,
                field_name=field_name,
                description=description,
                definition=description,
                extraction_rule=extraction_rule,
                prompt_group=prompt_group,
                source_prompt_subject=source_prompt_subject,
                output_order=start_order + offset,
                output_format="STRING",
            )
        )
    return fields


def _normalize_field_code(serial_number: str) -> str:
    return serial_number.replace("-", "_").upper()


def _strip_hash(line: str) -> str:
    return line.lstrip("#").strip()


def _populate_guide_sheet(
    sheet,
    *,
    company_name: str,
    department_name: str,
    team_name: str,
    classification_code: str,
    source_prompt_text_path: str,
) -> None:
    rows = [
        ["항목", "내용"],
        ["대상 조직", f"{company_name} / {department_name} / {team_name}"],
        ["ClassType 코드", classification_code],
        ["원본 프롬프트 기준", source_prompt_text_path],
        ["작성 원칙 1", "팀 전용 프롬프트 요소는 문장 단위로 유지하고, subject는 팀 내에서 중복 없이 관리한다."],
        ["작성 원칙 2", "키워드정의 시트는 키워드 1행 1정의 원칙으로 작성한다."],
        ["작성 원칙 3", "Serial Number는 현업 문서 기준 번호를 그대로 유지한다. 예: A-1, G-12"],
        ["작성 원칙 4", "AI Extraction Logic은 현업 문장을 그대로 보존하되, 항목별로 필요한 예외/우선순위를 분리해 기록한다."],
        ["작성 원칙 5", "class_type_value_code가 비어 있으면 모든 ClassTypeValue에 공통 적용되는 로직으로 간주한다."],
        ["작성 원칙 6", "Prompt Group은 description prompt 묶음 단위(A_H, I_U 등)로 유지한다."],
        ["작성 원칙 7", "system/classification/detail_instruction 프롬프트는 공통 요소가 아니라 팀 전용 자산으로 관리한다."],
        ["작성 원칙 8", "detail_format만 공통 응답 스키마 fallback으로 사용할 수 있으나, 필요 시 팀 전용으로 별도 정의할 수 있다."],
        ["작성 원칙 9", "class_type_value_code가 있으면 해당 ClassTypeValue에만 적용되는 스펙 정의로 처리한다."],
    ]
    for row in rows:
        sheet.append(row)
    sheet.column_dimensions["A"].width = 20
    sheet.column_dimensions["B"].width = 120
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def _populate_prompt_sheet(sheet, prompt_templates: Iterable[PromptTemplateSeed]) -> None:
    headers = [
        "subject",
        "prompt_type",
        "stage",
        "group_code",
        "version",
        "author",
        "prompt_text",
    ]
    sheet.append(headers)
    for prompt in prompt_templates:
        if prompt.subject.startswith("description_prompt_"):
            continue
        sheet.append(
            [
                prompt.subject,
                prompt.prompt_type,
                prompt.stage,
                prompt.group_code or "",
                prompt.version or "",
                prompt.author or "",
                prompt.prompt_text,
            ]
        )
    _format_sheet(sheet, text_columns={"G"})


def _populate_schema_sheet(sheet, *, company_name: str, department_name: str, team_name: str, classification_code: str) -> None:
    headers = [
        "company_name",
        "department_name",
        "team_name",
        "class_type_name",
        "class_type_code",
        "multi_product_yn",
        "description",
    ]
    sheet.append(headers)
    sheet.append(
        [
            company_name,
            department_name,
            team_name,
            "설계 대상 유형",
            classification_code,
            "Y",
            "문서에서 설계 대상 분류를 동적으로 판별하고, 이후 상세 항목 추출의 product_key로 사용한다.",
        ]
    )
    _format_sheet(sheet, text_columns={"A", "B", "C", "D", "E", "G"})


def _populate_keyword_sheet(
    sheet,
    *,
    company_name: str,
    department_name: str,
    team_name: str,
    classification_code: str,
    keyword_fields: Iterable[KeywordFieldSeed],
) -> None:
    headers = [
        "company_name",
        "department_name",
        "team_name",
        "class_type_code",
        "class_type_value_code",
        "class_type_value_name",
        "prompt_group",
        "serial_number",
        "spec_code",
        "category",
        "spec_name",
        "spec_description",
        "spec_definition",
        "output_format",
        "unit",
        "required_yn",
        "multi_product_yn",
        "priority_docs",
        "synonyms",
        "extraction_rule",
        "exceptions",
        "tacit_knowledge",
        "source_prompt_subject",
        "output_order",
    ]
    sheet.append(headers)
    for field in keyword_fields:
        sheet.append(
            [
                company_name,
                department_name,
                team_name,
                classification_code,
                field.class_type_value_code or "",
                field.class_type_value_name or "",
                field.prompt_group,
                field.serial_number,
                field.spec_code,
                field.spec_category,
                field.spec_name,
                field.spec_description,
                field.spec_definition,
                field.output_format,
                field.unit or "",
                "Y" if field.required_yn else "N",
                "Y" if field.multi_product_yn else "N",
                field.priority_docs or "",
                field.synonyms or "",
                field.extraction_rule,
                field.exceptions or "",
                field.tacit_knowledge or "",
                field.source_prompt_subject,
                field.output_order,
            ]
        )
    _format_sheet(sheet, text_columns={"A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "R", "S", "T", "U", "V", "W"})


def _populate_raw_prompt_sheet(sheet, prompt_templates: Iterable[PromptTemplateSeed]) -> None:
    sheet.append(["subject", "stage", "group_code", "prompt_text"])
    for prompt in prompt_templates:
        sheet.append([prompt.subject, prompt.stage, prompt.group_code or "", prompt.prompt_text])
    _format_sheet(sheet, text_columns={"A", "B", "C", "D"})


def _format_sheet(sheet, *, text_columns: set[str]) -> None:
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for column in text_columns:
        sheet.column_dimensions[column].width = 26 if column not in {"K", "L", "S", "D", "G"} else 80
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def _load_workbook(source: str | bytes):
    if isinstance(source, bytes):
        return load_workbook(BytesIO(source))
    return load_workbook(source)


def _resolve_prompt_sheet(workbook):
    for sheet_name in ("팀프롬프트", "공통프롬프트"):
        if sheet_name in workbook.sheetnames:
            return workbook[sheet_name]
    raise ValueError("팀프롬프트 시트가 필요하다. 하위 호환을 위해 공통프롬프트 시트도 허용한다.")


def _sheet_to_dicts(sheet) -> list[dict]:
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(value).strip() if value is not None else "" for value in rows[0]]
    results = []
    for row in rows[1:]:
        if row is None:
            continue
        item = {headers[index]: row[index] for index in range(len(headers))}
        if any(value not in (None, "") for value in item.values()):
            results.append(item)
    return results


def _normalize_row(row: dict, header_aliases: dict[str, tuple[str, ...]]) -> dict:
    normalized: dict[str, object] = {}
    for canonical_key, aliases in header_aliases.items():
        for alias in aliases:
            if alias in row:
                normalized[canonical_key] = row[alias]
                break
        else:
            normalized[canonical_key] = None
    return normalized


def _bool_from_cell(value, *, default: bool = False) -> bool:
    if value in (None, ""):
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    return normalized in {"y", "yes", "true", "1"}


def _none_if_blank(value) -> str | None:
    if value in (None, ""):
        return None
    text = str(value).strip()
    return text or None


def _int_if_present(value) -> int | None:
    if value in (None, ""):
        return None
    return int(value)


def _parse_rotating_detail_prompt(
    *,
    text: str,
    classification_value_code: str,
    classification_value_name: str,
    source_prompt_subject: str,
) -> tuple[str, list[KeywordFieldSeed]]:
    lines = [line.rstrip() for line in text.splitlines()]
    header_indexes = [index for index, line in enumerate(lines) if _ROTATING_HEADER_RE.match(line.strip())]
    if not header_indexes:
        raise ValueError(f"회전기 프롬프트에서 필드 정의를 찾을 수 없다: {source_prompt_subject}")

    common_instruction = "\n".join(line for line in lines[: header_indexes[0]] if line.strip()).strip()
    fields: list[KeywordFieldSeed] = []
    for offset, start in enumerate(header_indexes, start=1):
        end = header_indexes[offset] if offset < len(header_indexes) else len(lines)
        block = [line.strip() for line in lines[start:end] if line.strip()]
        match = _ROTATING_HEADER_RE.match(block[0])
        if match is None:
            continue
        serial_number = match.group("serial") or _normalize_identifier(match.group("field_code"))
        field_code = _normalize_identifier(match.group("serial") or match.group("field_code"))
        field_name = match.group("field_name").strip()
        category_name = _extract_tagged_value(block, "카테고리") or classification_value_name
        description = _extract_tagged_value(block, "항목에 대한 정의(설명)") or field_name
        extraction_rule = _extract_tagged_value(block, "문서상에서 추출로직") or "문서 명시값만 추출"
        exceptions = _extract_tagged_value(block, "기타 조건 및 제약사항")
        fields.append(
            KeywordFieldSeed(
                serial_number=serial_number,
                field_code=field_code,
                category_name=category_name,
                field_name=field_name,
                description=description,
                definition=description,
                extraction_rule=extraction_rule,
                prompt_group=classification_value_code,
                source_prompt_subject=source_prompt_subject,
                output_order=offset,
                classification_value_code=classification_value_code,
                classification_value_name=classification_value_name,
                exceptions=exceptions,
            )
        )
    return common_instruction, fields


def _extract_tagged_value(block: list[str], label: str) -> str | None:
    prefix = f"- {label}:"
    for line in block:
        if line.startswith(prefix):
            return line[len(prefix) :].strip()
    return None


def _normalize_identifier(value: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9]+", "_", value.upper()).strip("_")
    return normalized or "FIELD"
