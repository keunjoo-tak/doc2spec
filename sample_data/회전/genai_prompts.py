# =========================
# file: services/specdoc/ispec/genai_prompts.py
# =========================
"""
iSpec(AUTO_COMP) 프롬프트 로더.

Stage 1: 타입 판별 (system_prompt_1.txt, user_prompt_1.txt)
Stage 2: 값 추출 (system_prompt_2.txt, user_prompt_2_gen.txt / user_prompt_2_ele.txt)

프롬프트 파일은 이 모듈과 동일 디렉터리에 위치해야 함.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

# 프롬프트 파일 디렉터리 (이 파일과 동일 위치)
_PROMPT_DIR = os.path.dirname(os.path.abspath(__file__))


@lru_cache(maxsize=16)
def _load_prompt_file(filename: str) -> str:
    """프롬프트 파일을 로드하고 캐싱한다."""
    filepath = os.path.join(_PROMPT_DIR, filename)
    with open(filepath, "r", encoding="utf-8") as f:
        return f.read().strip()


# ---------------------------------------------------------------------------
# Stage 1 – 타입 판별 프롬프트
# ---------------------------------------------------------------------------
def get_type_detection_system_prompt() -> str:
    """Stage 1 시스템 프롬프트 반환."""
    return _load_prompt_file("system_prompt_1.txt")


def get_type_detection_user_prompt() -> str:
    """Stage 1 사용자 프롬프트 반환."""
    return _load_prompt_file("user_prompt_1.txt")


# ---------------------------------------------------------------------------
# Stage 2 – 값 추출 프롬프트
# ---------------------------------------------------------------------------
EquipmentFamily = Literal["motor", "generator", "alternator", "unknown"]


def get_extraction_system_prompt() -> str:
    """Stage 2 시스템 프롬프트 반환 (발전기/전동기 공통)."""
    return _load_prompt_file("system_prompt_2.txt")


def get_extraction_user_prompt(equipment_family: EquipmentFamily) -> str:
    """
    Stage 2 사용자 프롬프트 반환.

    Args:
        equipment_family: 설비 유형 (motor, generator, alternator, unknown)

    Returns:
        해당 설비 유형에 맞는 사용자 프롬프트 문자열
    """
    if equipment_family in ("generator", "alternator"):
        return _load_prompt_file("user_prompt_2_gen.txt")
    elif equipment_family == "motor":
        return _load_prompt_file("user_prompt_2_ele.txt")
    else:
        # unknown인 경우 발전기 프롬프트를 기본값으로 사용
        return _load_prompt_file("user_prompt_2_gen.txt")


def build_extraction_prompt(
    type_label: str,
    equipment_family: EquipmentFamily = "unknown",
) -> tuple[str, str]:
    """
    Stage 2 추출 프롬프트를 생성한다.

    Args:
        type_label: Stage 1에서 감지된 사양 변형 라벨
        equipment_family: 설비 유형 (motor, generator, alternator, unknown)

    Returns:
        tuple[str, str]: (시스템 프롬프트, 사용자 프롬프트)
    """
    system_prompt = get_extraction_system_prompt()
    user_prompt_base = get_extraction_user_prompt(equipment_family)

    # 타입 라벨과 JSON 스키마를 사용자 프롬프트에 추가
    user_prompt = f"""대상 타입: {type_label}

{user_prompt_base}

[출력 JSON 스키마]
{{
  "type_label": "{type_label}",
  "equipment_family": "{equipment_family}",
  "specifications": [
    {{
      "equipment_type": "motor 또는 generator",
      "category": "일반/전기/상세전기/기계 등",
      "item_name_kr": "항목 한글명",
      "item_name_en": "항목 영문명",
      "ispec_keyword": "ISPEC 키워드",
      "mul_code": "MUL_CODE",
      "extracted_value_raw": "문서 원문 그대로",
      "extracted_value_normalized": "정규화된 값",
      "unit": "단위 (없으면 N/A)",
      "status": "FOUND / NOT_FOUND / AMBIGUOUS / CONFLICT",
      "confidence": 0.95,
      "evidence_text": "근거 텍스트 (문서 인용)",
      "evidence_location": {{
        "page": 1,
        "section": "섹션/표/행 정보"
      }},
      "reasoning_summary": "추출 근거 요약 (1-2문장)",
      "notes": "추가 참고사항"
    }}
  ]
}}

위 스키마를 준수하여 JSON만 출력하세요. JSON 외 텍스트, 코드블록, 주석은 금지합니다.
"""
    return system_prompt, user_prompt


# ---------------------------------------------------------------------------
# Legacy 호환 (TYPE_DETECTION_PROMPT)
# ---------------------------------------------------------------------------
# 기존 코드 호환을 위해 유지하되, 새 함수 사용을 권장
TYPE_DETECTION_PROMPT = """\
You are an expert at analyzing rotating machine specification documents (motors, generators, alternators).

Your task is to determine how many **distinct equipment specifications** (types) are contained in the attached PDF document.

A "type" means a separate set of specifications — typically distinguished by different rated output (kW/kVA), voltage, pole count, or application. They may appear as separate tables, sections, columns, or pages within the same document.

### Instructions
1. Carefully scan the entire document.
2. Identify every distinct specification.
3. For each specification provide:
   - **type_label**: A short descriptive label (e.g. "Generator 500kW 450V", "Motor 200kW 6.6kV"). Use information from the document.
   - **description**: A one-sentence summary of the specification.
   - **equipment_family**: One of "motor", "generator", "alternator", or "unknown".
4. Return exactly one entry in the list if only one specification exists.
5. Do NOT fabricate specifications that are not present in the document.

Return the result strictly following the provided JSON schema.
"""
