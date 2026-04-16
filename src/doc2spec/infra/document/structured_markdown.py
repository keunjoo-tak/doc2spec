from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any


def _item_type_name(item: Any) -> str:
    return type(item).__name__


def _clean_inline_text(text: str) -> str:
    normalized = text.replace("\u00a0", " ")
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\s+([,.;:?!])", r"\1", normalized)
    return normalized.strip()


def _compact_blank_lines(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cell_value(cell: Any, field_name: str, default: Any = None) -> Any:
    if isinstance(cell, dict):
        return cell.get(field_name, default)
    return getattr(cell, field_name, default)


@dataclass(slots=True)
class MarginTextCandidate:
    page_no: int
    position: str
    text: str


class StructuredMarkdownFormatter:
    """Docling/OCR 결과를 LLM 입력용 구조화 마크다운으로 정규화한다."""

    _HEADER_TOP_RATIO = 0.84
    _FOOTER_BOTTOM_RATIO = 0.16
    _MAX_MARGIN_TEXT_LENGTH = 240
    _PAGE_MARKER_LEVEL = "##"
    _OCR_PROMPT = (
        "Convert this page into clean Markdown. Preserve the original document hierarchy, "
        "section headings, numbered and bulleted lists, tables, captions, page headers, page footers, "
        "and page numbers whenever visible. Use Markdown tables for tabular content. "
        "Do not summarize, translate, or omit repeated layout text."
    )

    @property
    def ocr_prompt(self) -> str:
        return self._OCR_PROMPT

    def format_docling_document(self, document: Any) -> str:
        page_heights = self._extract_page_heights(document)
        repeated_margin_text = self._detect_repeated_margin_text(document, page_heights)
        page_headers: dict[int, list[str]] = defaultdict(list)
        page_footers: dict[int, list[str]] = defaultdict(list)
        page_blocks: dict[int, list[tuple[float, float, int, Any]]] = defaultdict(list)

        for item, level in document.iterate_items(with_groups=True):
            item_type = _item_type_name(item)
            if item_type in {"GroupItem", "ListGroup"}:
                continue
            prov = self._first_provenance(item)
            if prov is None:
                continue
            page_no = int(getattr(prov, "page_no"))
            bbox = getattr(prov, "bbox", None)
            top = float(getattr(bbox, "t", 0.0) if bbox is not None else 0.0)
            left = float(getattr(bbox, "l", 0.0) if bbox is not None else 0.0)
            candidate_text = self._margin_text_for_item(item)
            if candidate_text:
                position = self._margin_position(prov, page_heights.get(page_no))
                candidate = MarginTextCandidate(page_no=page_no, position=position, text=candidate_text)
                if (candidate.page_no, candidate.position, candidate.text) in repeated_margin_text:
                    if position == "header":
                        page_headers[page_no].append(candidate_text)
                    elif position == "footer":
                        page_footers[page_no].append(candidate_text)
                    continue
            page_blocks[page_no].append((-top, left, level, item))

        all_page_numbers = set(page_blocks) | set(page_headers) | set(page_footers)
        rendered_pages: list[str] = []
        for page_no in sorted(all_page_numbers):
            lines = [f"{self._PAGE_MARKER_LEVEL} Page {page_no}"]
            for header_text in self._dedupe_preserve_order(page_headers.get(page_no, [])):
                lines.append(f"> Header: {header_text}")
            page_lines: list[str] = []
            for _, _, level, item in sorted(page_blocks[page_no]):
                rendered = self._render_docling_item(item, level)
                if rendered:
                    page_lines.append(rendered)
            if page_lines:
                lines.append("\n\n".join(page_lines))
            for footer_text in self._dedupe_preserve_order(page_footers.get(page_no, [])):
                lines.append(f"> Footer: {footer_text}")
            rendered_pages.append("\n\n".join(lines).strip())

        if not rendered_pages:
            return ""
        return _compact_blank_lines("\n\n".join(rendered_pages))

    def format_ocr_pages(self, page_markdowns: list[str]) -> str:
        cleaned_pages = [self._normalize_ocr_page(page_text) for page_text in page_markdowns]
        repeated_headers = self._detect_repeated_page_lines(cleaned_pages, from_start=True)
        repeated_footers = self._detect_repeated_page_lines(cleaned_pages, from_start=False)
        rendered_pages: list[str] = []
        for index, page_text in enumerate(cleaned_pages, start=1):
            lines = page_text.splitlines()
            page_header_lines = [
                line for line in lines[: min(3, len(lines))]
                if line in repeated_headers
            ]
            page_footer_lines = [
                line for line in lines[max(0, len(lines) - 3):]
                if line in repeated_footers
            ]
            body_lines = self._strip_repeated_margin_lines(lines, repeated_headers, repeated_footers)
            page_parts = [f"{self._PAGE_MARKER_LEVEL} Page {index}"]
            for header_line in page_header_lines:
                page_parts.append(f"> Header: {header_line}")
            body = "\n".join(body_lines).strip()
            if body:
                page_parts.append(body)
            for footer_line in page_footer_lines:
                page_parts.append(f"> Footer: {footer_line}")
            rendered_pages.append("\n\n".join(page_parts).strip())
        return _compact_blank_lines("\n\n".join(rendered_pages))

    def _extract_page_heights(self, document: Any) -> dict[int, float]:
        page_heights: dict[int, float] = {}
        for page_no, page in getattr(document, "pages", {}).items():
            size = getattr(page, "size", None)
            height = getattr(size, "height", None) if size is not None else None
            if height is not None:
                page_heights[int(page_no)] = float(height)
        return page_heights

    def _detect_repeated_margin_text(
        self,
        document: Any,
        page_heights: dict[int, float],
    ) -> set[tuple[int, str, str]]:
        candidates: list[MarginTextCandidate] = []
        frequency: Counter[tuple[str, str]] = Counter()
        page_count = max(len(page_heights), 1)

        for item, _level in document.iterate_items(with_groups=True):
            candidate_text = self._margin_text_for_item(item)
            if not candidate_text:
                continue
            prov = self._first_provenance(item)
            if prov is None:
                continue
            position = self._margin_position(prov, page_heights.get(int(getattr(prov, "page_no"))))
            if position == "body":
                continue
            candidate = MarginTextCandidate(
                page_no=int(getattr(prov, "page_no")),
                position=position,
                text=candidate_text,
            )
            candidates.append(candidate)
            frequency[(candidate.position, candidate.text)] += 1

        min_occurrences = max(2, math.ceil(page_count * 0.2))
        repeated: set[tuple[int, str, str]] = set()
        for candidate in candidates:
            if frequency[(candidate.position, candidate.text)] >= min_occurrences:
                repeated.add((candidate.page_no, candidate.position, candidate.text))
        return repeated

    def _margin_text_for_item(self, item: Any) -> str | None:
        item_type = _item_type_name(item)
        if item_type not in {"SectionHeaderItem", "TextItem", "ListItem"}:
            return None
        text = _clean_inline_text(getattr(item, "text", "") or "")
        if not text or len(text) > self._MAX_MARGIN_TEXT_LENGTH:
            return None
        return text

    def _margin_position(self, prov: Any, page_height: float | None) -> str:
        bbox = getattr(prov, "bbox", None)
        if bbox is None or not page_height:
            return "body"
        top = float(getattr(bbox, "t", 0.0))
        bottom = float(getattr(bbox, "b", 0.0))
        if top / page_height >= self._HEADER_TOP_RATIO:
            return "header"
        if bottom / page_height <= self._FOOTER_BOTTOM_RATIO:
            return "footer"
        return "body"

    def _first_provenance(self, item: Any) -> Any | None:
        prov = getattr(item, "prov", None) or []
        return prov[0] if prov else None

    def _render_docling_item(self, item: Any, level: int) -> str:
        item_type = _item_type_name(item)
        if item_type == "SectionHeaderItem":
            text = _clean_inline_text(getattr(item, "text", "") or "")
            if not text:
                return ""
            heading_level = min(6, max(3, level + 1))
            return f"{'#' * heading_level} {text}"
        if item_type == "ListItem":
            text = _clean_inline_text(getattr(item, "text", "") or "")
            if not text:
                return ""
            indent = "  " * max(0, level - 1)
            return f"{indent}- {text}"
        if item_type == "TableItem":
            return self._render_table(item)
        if item_type == "PictureItem":
            return self._render_picture(item)
        text = _clean_inline_text(getattr(item, "text", "") or "")
        return text

    def _render_table(self, item: Any) -> str:
        data = getattr(item, "data", None)
        grid = getattr(data, "grid", None)
        if not grid:
            return ""

        rows: list[list[str]] = []
        header_flags: list[bool] = []
        for row in grid:
            rendered_row: list[str] = []
            row_has_header = False
            for col_index, cell in enumerate(row):
                text = _clean_inline_text(str(_cell_value(cell, "text", "") or ""))
                start_col = _cell_value(cell, "start_col_offset_idx", 0)
                if start_col != col_index:
                    text = ""
                rendered_row.append(text)
                row_has_header = row_has_header or bool(_cell_value(cell, "column_header", False))
            if any(rendered_row):
                rows.append(rendered_row)
                header_flags.append(row_has_header)

        if not rows:
            return ""

        header_row_count = 0
        for is_header in header_flags:
            if not is_header:
                break
            header_row_count += 1
        header_row_count = max(1, header_row_count)
        header_rows = rows[:header_row_count]
        body_rows = rows[header_row_count:]
        header = self._merge_table_header_rows(header_rows)
        if not any(header):
            header = [f"Column {index + 1}" for index in range(len(rows[0]))]
        table_lines = [
            "|" + "|".join(header) + "|",
            "|" + "|".join(["---"] * len(header)) + "|",
        ]
        for row in body_rows:
            normalized_row = row[: len(header)] + [""] * max(0, len(header) - len(row))
            table_lines.append("|" + "|".join(normalized_row[: len(header)]) + "|")
        captions = self._extract_captions(item)
        if captions:
            table_lines.insert(0, f"*Table: {' / '.join(captions)}*")
        return "\n".join(table_lines)

    def _merge_table_header_rows(self, rows: list[list[str]]) -> list[str]:
        width = max((len(row) for row in rows), default=0)
        merged: list[str] = []
        for col_idx in range(width):
            parts = []
            for row in rows:
                if col_idx < len(row) and row[col_idx]:
                    if row[col_idx] not in parts:
                        parts.append(row[col_idx])
            merged.append("<br>".join(parts))
        return merged

    def _render_picture(self, item: Any) -> str:
        captions = self._extract_captions(item)
        if captions:
            return "\n".join(f"*Figure: {caption}*" for caption in captions)
        return "[Image]"

    def _extract_captions(self, item: Any) -> list[str]:
        captions = getattr(item, "captions", None) or []
        normalized = []
        for caption in captions:
            text = getattr(caption, "text", None)
            if text is None and isinstance(caption, dict):
                text = caption.get("text")
            cleaned = _clean_inline_text(str(text or ""))
            if cleaned:
                normalized.append(cleaned)
        return self._dedupe_preserve_order(normalized)

    def _normalize_ocr_page(self, page_text: str) -> str:
        lines = []
        last_blank = False
        for raw_line in page_text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            line = raw_line.rstrip()
            if line.lstrip().startswith("|"):
                line = re.sub(r"[ \t]+", " ", line)
            else:
                line = _clean_inline_text(line)
            if not line:
                if not last_blank:
                    lines.append("")
                last_blank = True
                continue
            lines.append(line)
            last_blank = False
        return "\n".join(lines).strip()

    def _detect_repeated_page_lines(self, pages: list[str], from_start: bool) -> set[str]:
        counter: Counter[str] = Counter()
        for page in pages:
            lines = [line for line in page.splitlines() if line]
            sample = lines[:3] if from_start else lines[-3:]
            for line in sample:
                if len(line) <= self._MAX_MARGIN_TEXT_LENGTH:
                    counter[line] += 1
        threshold = max(2, math.ceil(max(len(pages), 1) * 0.2))
        return {line for line, count in counter.items() if count >= threshold}

    def _strip_repeated_margin_lines(
        self,
        lines: list[str],
        repeated_headers: set[str],
        repeated_footers: set[str],
    ) -> list[str]:
        start = 0
        end = len(lines)
        while start < end and lines[start] in repeated_headers:
            start += 1
        while end > start and lines[end - 1] in repeated_footers:
            end -= 1
        return lines[start:end]

    def _dedupe_preserve_order(self, values: list[str]) -> list[str]:
        seen: set[str] = set()
        deduped = []
        for value in values:
            if value in seen:
                continue
            seen.add(value)
            deduped.append(value)
        return deduped
