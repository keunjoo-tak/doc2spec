# =========================
# file: services/specdoc/workers/ispec_worker.py
# =========================
"""
iSpec Worker (AUTO_COMP) — 2단계 Gemini 파이프라인.

Stage 1: PDF 내 사양 타입 감지 + 설비 유형(motor/generator) 판별
Stage 2: 타입별 스펙 항목 추출 (설비 유형에 따른 프롬프트 분기)

I/O
- 입력: proj_no, rfq_no, customer, pdf_path, output_dir
- 출력: output_dir/result.json  (items + structured)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional

from utils.gemini_client import GeminiClientProvider
from services.specdoc.config import SpecDocConfig
from services.specdoc.ispec.genai_prompts import (
    EquipmentFamily,
    get_type_detection_system_prompt,
    get_type_detection_user_prompt,
    build_extraction_prompt,
)
from services.specdoc.ispec.response_schemas import (
    ROTATING_CATEGORY_FIELDS,
    MOTOR_FIELD_TO_MUL_CODE,
    GENERATOR_FIELD_TO_MUL_CODE,
    ISPEC_EXTRACTION_SCHEMA,
    TYPE_DETECTION_SCHEMA,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IspecWorkerResult:
    """iSpec worker 실행 결과."""

    output_json_path: str


# -------------------------
# Runtime (config + semaphore)
# -------------------------
@dataclass
class _IspecRuntime:
    """설정 + 동시성 제어를 묶는 런타임 컨테이너(싱글톤). Client는 GeminiClientProvider에서 조회."""

    cfg: SpecDocConfig
    semaphore: threading.Semaphore


_RUNTIME: Optional[_IspecRuntime] = None


def _get_runtime() -> _IspecRuntime:
    """런타임 싱글톤 생성/반환. Gemini client는 GeminiClientProvider.get_client()로 조회."""
    global _RUNTIME
    if _RUNTIME:
        return _RUNTIME

    cfg = SpecDocConfig()
    sem = threading.Semaphore(max(1, int(cfg.gemini_max_concurrency or 1)))
    _RUNTIME = _IspecRuntime(cfg=cfg, semaphore=sem)
    return _RUNTIME


# -------------------------
# Helpers
# -------------------------
_JSON_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)


def _extract_json_obj(text: str) -> Dict[str, Any]:
    """모델 응답에서 JSON object({...})만 추출해 dict로 파싱."""
    if not text:
        raise ValueError("Empty model response")

    m = _JSON_OBJ_RE.search(text)
    if not m:
        raise ValueError(f"JSON object not found in response: {text[:300]}")

    raw = m.group(0).strip()
    return json.loads(raw)


def _make_pdf_part(pdf_bytes: bytes) -> Any:
    """google-genai 입력 타입 Part 생성."""
    try:
        from google.genai import types

        return types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf")
    except Exception:
        logger.warning("Failed to build types.Part.from_bytes; fallback to raw bytes.")
        return pdf_bytes


def _normalize_equipment_family(raw: str) -> EquipmentFamily:
    """equipment_family 문자열을 정규화."""
    raw_lower = (raw or "").lower().strip()
    if raw_lower in ("motor", "전동기"):
        return "motor"
    elif raw_lower in ("generator", "발전기"):
        return "generator"
    elif raw_lower in ("alternator", "교류발전기"):
        return "alternator"
    else:
        return "unknown"


# -------------------------
# Gemini 호출 (response_schema 지원)
# -------------------------
async def _generate_with_retries(
    system_prompt: str,
    user_prompt: str,
    pdf_path: str,
    *,
    response_schema: Optional[Dict[str, Any]] = None,
    temperature: Optional[float] = None,
    max_output_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Gemini 모델 호출(비동기) + 재시도(backoff) 래퍼.

    Args:
        system_prompt: 시스템 프롬프트 문자열
        user_prompt: 사용자 프롬프트 문자열
        pdf_path: PDF 파일 경로
        response_schema: Gemini response_schema (dict). 주어지면 구조화 JSON 출력 강제.
        temperature: 모델 temperature (None이면 cfg 기본값)
        max_output_tokens: 최대 출력 토큰 (None이면 cfg 기본값)

    Returns:
        Dict[str, Any]: 모델 출력 JSON(dict)
    """
    rt = _get_runtime()
    client = GeminiClientProvider.get_client("rmd_gemini")

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    pdf_part = _make_pdf_part(pdf_bytes)

    gen_cfg: Dict[str, Any] = {
        "temperature": (
            temperature
            if temperature is not None
            else float(rt.cfg.gemini_temperature or 0.2)
        ),
        "max_output_tokens": (
            max_output_tokens
            if max_output_tokens is not None
            else int(rt.cfg.gemini_max_output_tokens or 8192)
        ),
    }

    if response_schema is not None:
        gen_cfg["response_mime_type"] = "application/json"
        gen_cfg["response_schema"] = response_schema

    # 시스템 프롬프트가 있는 경우 system_instruction 사용
    if system_prompt:
        gen_cfg["system_instruction"] = system_prompt

    MAX_RETRIES = 3
    last_exc: Optional[BaseException] = None

    for attempt in range(1, MAX_RETRIES + 1):
        await asyncio.to_thread(rt.semaphore.acquire)
        try:
            # contents: [PDF, 사용자 프롬프트]
            resp = await client.aio.models.generate_content(
                model=(rt.cfg.gemini_model or "gemini-2.5-pro"),
                contents=[pdf_part, user_prompt],
                config=gen_cfg,
            )

            text = getattr(resp, "text", None)
            if not text:
                text = str(resp)

            if response_schema is not None:
                return json.loads(text)
            return _extract_json_obj(text)

        except Exception as e:
            last_exc = e
            logger.warning(f"[ispec-genai] attempt={attempt} failed: {e}")
            await asyncio.sleep(min(2**attempt, 8))
        finally:
            try:
                rt.semaphore.release()
            except Exception:
                pass

    assert last_exc is not None
    raise last_exc


# -------------------------
# Stage 1: 타입 감지 + 설비 유형 판별
# -------------------------
async def _detect_types(pdf_path: str) -> List[Dict[str, Any]]:
    """
    PDF에서 사양 변형(type) 목록과 설비 유형을 감지한다.

    Returns:
        List[Dict] — 각 원소는 {type_label, description, equipment_family, ...}
    """
    cfg = SpecDocConfig()
    try:
        system_prompt = get_type_detection_system_prompt()
        user_prompt = get_type_detection_user_prompt()

        data = await _generate_with_retries(
            system_prompt,
            user_prompt,
            pdf_path,
            response_schema=TYPE_DETECTION_SCHEMA,
            temperature=float(getattr(cfg, "gemini_type_detection_temperature", 0.1)),
            max_output_tokens=int(
                getattr(cfg, "gemini_type_detection_max_tokens", 4096)
            ),
        )

        types = data.get("types", [])
        if not types:
            logger.warning("[ispec] Stage 1 returned empty types list; using fallback.")
            return [
                {
                    "type_label": "DEFAULT",
                    "description": "",
                    "equipment_family": "unknown",
                }
            ]

        # equipment_family 정규화
        for t in types:
            raw_family = t.get("equipment_family", "unknown")
            t["equipment_family"] = _normalize_equipment_family(raw_family)

        max_types = int(getattr(cfg, "ispec_max_types", 10))
        if len(types) > max_types:
            logger.warning(
                f"[ispec] Stage 1 detected {len(types)} types, truncating to {max_types}."
            )
            types = types[:max_types]

        # 로깅: 감지된 타입과 설비 유형
        for t in types:
            logger.info(
                f"[ispec] Detected type: {t.get('type_label')} "
                f"(equipment_family={t.get('equipment_family')})"
            )

        return types

    except Exception as e:
        logger.error(
            f"[ispec] Stage 1 (타입 감지) 실패: {e}; fallback 사용.", exc_info=True
        )
        return [
            {"type_label": "DEFAULT", "description": "", "equipment_family": "unknown"}
        ]


# -------------------------
# Stage 2: 타입별 스펙 추출
# -------------------------
async def _extract_for_type(pdf_path: str, type_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    단일 사양 변형에 대한 스펙 항목을 추출한다.
    설비 유형(equipment_family)에 따라 발전기/전동기 프롬프트를 선택한다.

    Returns:
        구조화된 dict (type_label, equipment_family, specifications: [...])
    """
    type_label = type_info.get("type_label", "DEFAULT")
    equipment_family: EquipmentFamily = type_info.get("equipment_family", "unknown")

    logger.info(
        f"[ispec] Stage 2: extracting specs for type='{type_label}', "
        f"equipment_family='{equipment_family}'"
    )

    system_prompt, user_prompt = build_extraction_prompt(
        type_label=type_label,
        equipment_family=equipment_family,
    )

    result = await _generate_with_retries(
        system_prompt,
        user_prompt,
        pdf_path,
        response_schema=ISPEC_EXTRACTION_SCHEMA,
    )

    # 결과에 equipment_family가 없으면 추가
    if "equipment_family" not in result:
        result["equipment_family"] = equipment_family

    return result


# -------------------------
# 레거시 변환
# -------------------------
def _flatten_to_legacy_items(
    structured: Dict[str, Any],
    proj_no: str,
    rfq_no: str,
) -> List[Dict[str, Any]]:
    """
    구조화된 추출 결과를 레거시 {MUL_CODE, MUL_CODEVAL, ...} 형식으로 변환.
    새 스키마: specifications 배열 → 각 항목에 equipment_type, category, item_name_kr, mul_code,
              extracted_value_raw, extracted_value_normalized, unit, status, confidence,
              evidence_text, evidence_location, reasoning_summary, notes
    """
    type_label = structured.get("type_label", "DEFAULT")
    equipment_family = structured.get("equipment_family", "unknown")
    specifications = structured.get("specifications", [])
    items: List[Dict[str, Any]] = []

    for spec in specifications:
        if not isinstance(spec, dict):
            continue

        # 새 스키마 필드
        equipment_type = spec.get("equipment_type", "")
        category = spec.get("category", "")
        item_name_kr = spec.get("item_name_kr", "")
        item_name_en = spec.get("item_name_en", "")
        ispec_keyword = spec.get("ispec_keyword", "")
        mul_code = spec.get("mul_code", "")
        extracted_value_raw = spec.get("extracted_value_raw", "")
        extracted_value_normalized = spec.get(
            "extracted_value_normalized", extracted_value_raw
        )
        unit = spec.get("unit", "N/A")
        status = spec.get("status", "FOUND")
        confidence = spec.get("confidence", 0.0)
        evidence_text = spec.get("evidence_text", "")
        evidence_location = spec.get("evidence_location", {})
        reasoning_summary = spec.get("reasoning_summary", "")
        notes = spec.get("notes", "")

        # status가 NOT_FOUND인 경우 스킵
        if status == "NOT_FOUND":
            continue

        # 값이 비어있는 경우 스킵
        if not extracted_value_raw or extracted_value_raw == "N/A":
            continue

        # MUL_CODE가 없으면 item_name_kr에서 매핑 시도
        if not mul_code:
            if equipment_family == "motor":
                mul_code = MOTOR_FIELD_TO_MUL_CODE.get(item_name_kr, item_name_kr)
            else:
                mul_code = GENERATOR_FIELD_TO_MUL_CODE.get(item_name_kr, item_name_kr)

        # evidence_location에서 page 추출
        source_page = 0
        if isinstance(evidence_location, dict):
            source_page = evidence_location.get("page", 0)

        items.append(
            {
                "MUL_CODE": mul_code,
                "MUL_CODEVAL": str(extracted_value_normalized),
                "MUL_CODEVAL_RAW": str(extracted_value_raw),
                "UNIT": unit,
                "STATUS": status,
                "CONFIDENCE": confidence,
                "EVIDENCE_TEXT": evidence_text,
                "SOURCE_PAGE": source_page,
                "EVIDENCE_SECTION": (
                    evidence_location.get("section", "")
                    if isinstance(evidence_location, dict)
                    else ""
                ),
                "REASONING": reasoning_summary,
                "NOTES": notes,
                "PROJ_NO": proj_no,
                "RFQ_NO": rfq_no,
                "SPEC_TYPE": type_label,
                "TYPE_LABEL": type_label,
                "EQUIPMENT_FAMILY": equipment_family,
                "EQUIPMENT_TYPE": equipment_type,
                "CATEGORY": category,
                "FIELD_NAME_KR": item_name_kr,
                "FIELD_NAME_EN": item_name_en,
                "ISPEC_KEYWORD": ispec_keyword,
            }
        )

    return items


# -------------------------
# 메인 엔트리 (비동기)
# -------------------------
async def run_ispec_job_local_async(
    *,
    proj_no: str,
    rfq_no: str,
    customer: str,
    pdf_path: str,
    output_dir: str,
) -> IspecWorkerResult:
    """
    2단계 Gemini 파이프라인으로 iSpec(AUTO_COMP) 작업을 실행한다.

    Stage 1: 타입 감지 + 설비 유형 판별
    Stage 2: 타입별 스펙 추출 (설비 유형에 따른 프롬프트 분기, 병렬)
    """
    os.makedirs(output_dir, exist_ok=True)

    t0 = time.time()

    # Stage 1: 타입 감지 + 설비 유형 판별
    logger.info(
        f"[ispec] Stage 1: detecting types and equipment family from PDF (customer={customer})"
    )
    types = await _detect_types(pdf_path)
    logger.info(f"[ispec] Stage 1 result: {len(types)} type(s) detected")

    # 설비 유형별 통계 로깅
    motor_count = sum(1 for t in types if t.get("equipment_family") == "motor")
    generator_count = sum(
        1 for t in types if t.get("equipment_family") in ("generator", "alternator")
    )
    unknown_count = sum(1 for t in types if t.get("equipment_family") == "unknown")
    logger.info(
        f"[ispec] Equipment family breakdown: "
        f"motor={motor_count}, generator={generator_count}, unknown={unknown_count}"
    )

    # Stage 2: 타입별 추출 (병렬)
    logger.info(f"[ispec] Stage 2: extracting specs for {len(types)} type(s)")
    tasks = [_extract_for_type(pdf_path, t) for t in types]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # 결과 병합
    all_items: List[Dict[str, Any]] = []
    all_structured: List[Dict[str, Any]] = []
    failed_count = 0

    for i, result in enumerate(results):
        if isinstance(result, BaseException):
            logger.error(
                f"[ispec] Stage 2 failed for type '{types[i].get('type_label', '?')}': {result}"
            )
            failed_count += 1
            continue

        all_structured.append(result)
        all_items.extend(_flatten_to_legacy_items(result, proj_no, rfq_no))

    if failed_count == len(types):
        raise RuntimeError(
            f"All {len(types)} type extraction(s) failed. "
            "Check logs for individual errors."
        )

    dt = time.time() - t0
    logger.info(
        f"[ispec] done in {dt:.2f}s — "
        f"{len(types)} type(s), {len(all_items)} item(s), "
        f"{failed_count} failure(s), customer={customer}"
    )

    # Intoras API 호환 items 생성
    legacy_items = []
    for it in all_items:
        legacy_items.append(
            {
                "MUL_CODE": it["MUL_CODE"],
                "MUL_CODEVAL": it["MUL_CODEVAL"],
                "MUL_CODEVAL_RAW": it.get("MUL_CODEVAL_RAW", it["MUL_CODEVAL"]),
                "UNIT": it.get("UNIT", "N/A"),
                "STATUS": it.get("STATUS", "FOUND"),
                "CONFIDENCE": it.get("CONFIDENCE", 0.0),
                "EVIDENCE_TEXT": it.get("EVIDENCE_TEXT", ""),
                "SOURCE_PAGE": it.get("SOURCE_PAGE", 0),
                "EVIDENCE_SECTION": it.get("EVIDENCE_SECTION", ""),
                "REASONING": it.get("REASONING", ""),
                "NOTES": it.get("NOTES", ""),
                "PROJ_NO": it["PROJ_NO"],
                "RFQ_NO": it["RFQ_NO"],
                "SPEC_TYPE": it.get("SPEC_TYPE", ""),
                "EQUIPMENT_FAMILY": it.get("EQUIPMENT_FAMILY", "unknown"),
                "EQUIPMENT_TYPE": it.get("EQUIPMENT_TYPE", ""),
                "CATEGORY": it.get("CATEGORY", ""),
                "FIELD_NAME_KR": it.get("FIELD_NAME_KR", ""),
                "FIELD_NAME_EN": it.get("FIELD_NAME_EN", ""),
                "ISPEC_KEYWORD": it.get("ISPEC_KEYWORD", ""),
            }
        )

    data = {
        "items": legacy_items,
        "structured": all_structured,
        "stage1_types": types,  # Stage 1 결과도 포함 (디버깅용)
    }

    out_path = os.path.join(output_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    return IspecWorkerResult(output_json_path=out_path)


# -------------------------
# 메인 엔트리 (동기 래퍼)
# -------------------------
def run_ispec_job_local(
    *,
    proj_no: str,
    rfq_no: str,
    customer: str,
    pdf_path: str,
    output_dir: str,
) -> IspecWorkerResult:
    """동기 환경용 래퍼. 이벤트 루프가 이미 존재하면 에러를 발생시킨다."""
    try:
        asyncio.get_running_loop()
        raise RuntimeError(
            "run_ispec_job_local() cannot be called from a running event loop. "
            "Use await run_ispec_job_local_async(...) instead."
        )
    except RuntimeError as e:
        if "Use await run_ispec_job_local_async" in str(e):
            raise

    return asyncio.run(
        run_ispec_job_local_async(
            proj_no=proj_no,
            rfq_no=rfq_no,
            customer=customer,
            pdf_path=pdf_path,
            output_dir=output_dir,
        )
    )
