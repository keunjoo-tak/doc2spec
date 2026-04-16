from pathlib import Path

from doc2spec.workflows.extraction.document_bundle_parser import DocumentBundleParser


class _FakeConversionDocument:
    def __init__(self, markdown: str) -> None:
        self._markdown = markdown

    def export_to_markdown(self) -> str:
        return self._markdown


class _FakeConversionResult:
    def __init__(self, markdown: str) -> None:
        self.document = _FakeConversionDocument(markdown)


class _FakeConverter:
    def __init__(self, markdown: str, should_fail: bool = False) -> None:
        self._markdown = markdown
        self._should_fail = should_fail

    def convert(self, path: Path) -> _FakeConversionResult:
        if self._should_fail:
            raise RuntimeError("docling failed")
        return _FakeConversionResult(self._markdown)


class _FakeDoclingParser:
    def __init__(self, converter: _FakeConverter) -> None:
        self._converter = converter

    def get_converter(self) -> _FakeConverter:
        return self._converter

    def convert_to_lossless_json(self, file_path: str) -> dict[str, object]:
        return {
            "schema_name": "doc2spec.docling.lossless.v1",
            "pages": [{"page_no": 1}],
            "items": [
                {
                    "item_type": "TextItem",
                    "level": 1,
                    "page_no": 1,
                    "text": self._converter._markdown,
                    "raw": {"text": self._converter._markdown},
                }
            ],
            "text_content": self._converter._markdown,
        }

    def extract_text_from_lossless_json(self, payload: dict[str, object]) -> str:
        return str(payload.get("text_content") or "")


class _FakeRenderer:
    def render_to_png_paths(self, pdf_path: str, scale: float = 2.0) -> tuple[object, list[str]]:
        class _TempDir:
            def cleanup(self) -> None:
                return None

        return _TempDir(), ["/tmp/page1.png", "/tmp/page2.png"]


class _FakeGlmOcrClient:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.prompts: list[str] = []

    def recognize_image(self, image_path: str, prompt: str = "Text Recognition:") -> str:
        self.calls.append(image_path)
        self.prompts.append(prompt)
        return f"Shared Header\nocr:{Path(image_path).name}\nShared Footer"


def test_document_bundle_parser_uses_docling_for_text_rich_document() -> None:
    parser = DocumentBundleParser(
        parser=_FakeDoclingParser(_FakeConverter("rich enough text " * 50)),  # type: ignore[arg-type]
        page_renderer=_FakeRenderer(),  # type: ignore[arg-type]
        glm_ocr_client=_FakeGlmOcrClient(),  # type: ignore[arg-type]
        enable_glm_ocr_fallback=True,
        document_text_min_length=100,
    )

    parsed = parser.parse_file("/tmp/sample.pdf")

    assert parsed.parse_method == "docling_json"
    assert parsed.lossless_json is not None
    assert "rich enough text" in parsed.text_content


def test_document_bundle_parser_falls_back_to_glm_ocr_on_failure() -> None:
    glm_client = _FakeGlmOcrClient()
    parser = DocumentBundleParser(
        parser=_FakeDoclingParser(_FakeConverter("", should_fail=True)),  # type: ignore[arg-type]
        page_renderer=_FakeRenderer(),  # type: ignore[arg-type]
        glm_ocr_client=glm_client,  # type: ignore[arg-type]
        enable_glm_ocr_fallback=True,
        document_text_min_length=100,
    )

    parsed = parser.parse_file("/tmp/sample.pdf")

    assert parsed.parse_method == "glm_ocr"
    assert glm_client.calls == ["/tmp/page1.png", "/tmp/page2.png"]
    assert all("Preserve the original document hierarchy" in prompt for prompt in glm_client.prompts)
    assert parsed.lossless_json is not None
    assert parsed.text_content
    assert "## Page 1" in parsed.markdown
    assert "## Page 2" in parsed.markdown
    assert parsed.markdown.count("> Header: Shared Header") == 2
    assert parsed.markdown.count("> Footer: Shared Footer") == 2
