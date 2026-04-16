from __future__ import annotations

from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any


class LosslessJsonFormatter:
    """Docling 문서를 JSON-safe lossless 구조로 정규화한다."""

    _MAX_SERIALIZE_DEPTH = 8

    def format_docling_document(self, document: Any) -> dict[str, Any]:
        page_entries = []
        for page_no, page in getattr(document, "pages", {}).items():
            page_entries.append(
                {
                    "page_no": int(page_no),
                    "raw": self._to_json_compatible(page),
                }
            )

        items = []
        text_lines: list[str] = []
        for item, level in document.iterate_items(with_groups=True):
            item_type = type(item).__name__
            prov = self._first_provenance(item)
            page_no = getattr(prov, "page_no", None) if prov is not None else None
            text = self._extract_text(item)
            if text:
                text_lines.append(text)
            items.append(
                {
                    "item_type": item_type,
                    "level": level,
                    "page_no": int(page_no) if page_no is not None else None,
                    "text": text or "",
                    "raw": self._to_json_compatible(item),
                }
            )

        return {
            "schema_name": "doc2spec.docling.lossless.v1",
            "page_count": len(page_entries),
            "pages": page_entries,
            "items": items,
            "text_content": "\n".join(text_lines).strip(),
        }

    def extract_text_content(self, payload: dict[str, Any]) -> str:
        text = str(payload.get("text_content") or "").strip()
        if text:
            return text
        lines: list[str] = []
        for item in payload.get("items", []):
            line = str(item.get("text") or "").strip()
            if line:
                lines.append(line)
        return "\n".join(lines).strip()

    def _first_provenance(self, item: Any) -> Any | None:
        prov = getattr(item, "prov", None) or []
        return prov[0] if prov else None

    def _extract_text(self, item: Any) -> str | None:
        text = getattr(item, "text", None)
        if text is not None:
            normalized = " ".join(str(text).split()).strip()
            if normalized:
                return normalized
        captions = getattr(item, "captions", None) or []
        caption_texts: list[str] = []
        for caption in captions:
            raw_text = getattr(caption, "text", None)
            if raw_text is None and isinstance(caption, dict):
                raw_text = caption.get("text")
            normalized = " ".join(str(raw_text or "").split()).strip()
            if normalized:
                caption_texts.append(normalized)
        if caption_texts:
            return " / ".join(caption_texts)
        return None

    def _to_json_compatible(
        self,
        value: Any,
        *,
        depth: int = 0,
        seen: set[int] | None = None,
    ) -> Any:
        if seen is None:
            seen = set()
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, Path):
            return str(value)
        if depth >= self._MAX_SERIALIZE_DEPTH:
            return repr(value)
        if isinstance(value, dict):
            return {
                str(key): self._to_json_compatible(item, depth=depth + 1, seen=seen)
                for key, item in value.items()
            }
        if isinstance(value, (list, tuple, set)):
            return [self._to_json_compatible(item, depth=depth + 1, seen=seen) for item in value]
        object_id = id(value)
        if object_id in seen:
            return {"__type__": type(value).__name__, "__ref__": "cycle"}
        seen.add(object_id)
        try:
            if hasattr(value, "model_dump"):
                dumped = value.model_dump()
                return self._to_json_compatible(dumped, depth=depth + 1, seen=seen)
            if is_dataclass(value):
                return self._to_json_compatible(asdict(value), depth=depth + 1, seen=seen)
            if hasattr(value, "__dict__"):
                raw = {
                    key: item
                    for key, item in vars(value).items()
                    if not key.startswith("_")
                }
                return {
                    "__type__": type(value).__name__,
                    **self._to_json_compatible(raw, depth=depth + 1, seen=seen),
                }
            if hasattr(value, "__slots__"):
                raw = {
                    slot: getattr(value, slot)
                    for slot in value.__slots__
                    if hasattr(value, slot)
                }
                return {
                    "__type__": type(value).__name__,
                    **self._to_json_compatible(raw, depth=depth + 1, seen=seen),
                }
            return repr(value)
        finally:
            seen.discard(object_id)
