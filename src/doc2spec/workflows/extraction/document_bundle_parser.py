import logging
from pathlib import Path

from doc2spec.domain.extraction.models import ParsedDocument
from doc2spec.infra.document.docling_parser import DoclingParser
from doc2spec.infra.document.pdf_renderer import PdfPageRenderer
from doc2spec.infra.document.structured_json import LosslessJsonFormatter
from doc2spec.infra.document.structured_markdown import StructuredMarkdownFormatter
from doc2spec.infra.llm.client import GlmOcrClient


class DocumentBundleParser:
    """문서별 파싱 경로를 선택한다."""

    def __init__(
        self,
        parser: DoclingParser,
        page_renderer: PdfPageRenderer,
        glm_ocr_client: GlmOcrClient,
        enable_glm_ocr_fallback: bool,
        document_text_min_length: int,
    ) -> None:
        self._parser = parser
        self._page_renderer = page_renderer
        self._glm_ocr_client = glm_ocr_client
        self._enable_glm_ocr_fallback = enable_glm_ocr_fallback
        self._document_text_min_length = document_text_min_length
        self._logger = logging.getLogger(__name__)
        self._json_formatter = LosslessJsonFormatter()
        self._markdown_formatter = StructuredMarkdownFormatter()

    def parse_files(self, file_paths: list[str]) -> list[ParsedDocument]:
        """문서 묶음을 파싱한다."""
        self._logger.info("document bundle parse started file_count=%s", len(file_paths))
        return [self.parse_file(file_path) for file_path in file_paths]

    def parse_file(self, file_path: str) -> ParsedDocument:
        """단일 문서를 파싱한다."""
        path = Path(file_path)
        self._logger.info("document parse started file=%s", path.name)
        try:
            if hasattr(self._parser, "convert_to_lossless_json"):
                lossless_json = self._parser.convert_to_lossless_json(str(path))
                text_content = self._parser.extract_text_from_lossless_json(lossless_json)
            else:
                conversion_result = self._parser.get_converter().convert(path)
                lossless_json = self._json_formatter.format_docling_document(conversion_result.document)
                text_content = self._json_formatter.extract_text_content(lossless_json)
            if self._should_use_ocr_fallback(text_content):
                self._logger.info("document parse switching to glm_ocr fallback file=%s", path.name)
                return self._parse_with_glm_ocr(path)
            self._logger.info(
                "document parse completed file=%s method=docling_json text_chars=%s item_count=%s",
                path.name,
                len(text_content),
                len(lossless_json.get("items", [])),
            )
            return ParsedDocument(
                source_file=path.name,
                lossless_json=lossless_json,
                text_content=text_content,
                parse_method="docling_json",
            )
        except Exception:
            self._logger.exception("document parse failed file=%s fallback_enabled=%s", path.name, self._enable_glm_ocr_fallback)
            if not self._enable_glm_ocr_fallback:
                raise
            return self._parse_with_glm_ocr(path)

    def _parse_with_glm_ocr(self, path: Path) -> ParsedDocument:
        if not self._enable_glm_ocr_fallback:
            raise RuntimeError("GLM-OCR fallback이 비활성화되어 있다.")
        self._logger.info("glm_ocr fallback started file=%s", path.name)
        temp_dir, image_paths = self._page_renderer.render_to_png_paths(str(path))
        self._logger.info("glm_ocr fallback rendered pages file=%s page_count=%s", path.name, len(image_paths))
        try:
            page_texts = [
                self._glm_ocr_client.recognize_image(
                    image_path,
                    prompt=self._markdown_formatter.ocr_prompt,
                )
                for image_path in image_paths
            ]
        finally:
            temp_dir.cleanup()
        combined_markdown = self._markdown_formatter.format_ocr_pages(page_texts)
        structured_payload = {
            "schema_name": "doc2spec.ocr.lossless.v1",
            "page_count": len(page_texts),
            "pages": [
                {
                    "page_no": index,
                    "ocr_markdown": page_text,
                }
                for index, page_text in enumerate(page_texts, start=1)
            ],
            "text_content": combined_markdown,
        }
        self._logger.info(
            "glm_ocr fallback completed file=%s page_count=%s text_chars=%s",
            path.name,
            len(image_paths),
            len(combined_markdown),
        )
        return ParsedDocument(
            source_file=path.name,
            lossless_json=structured_payload,
            text_content=combined_markdown,
            markdown=combined_markdown,
            parse_method="glm_ocr",
        )

    def _should_use_ocr_fallback(self, text_content: str) -> bool:
        stripped = "".join(text_content.split())
        return self._enable_glm_ocr_fallback and len(stripped) < self._document_text_min_length
