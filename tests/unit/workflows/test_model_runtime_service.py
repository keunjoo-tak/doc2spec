import asyncio
from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile

from doc2spec.workflows.model_runtime.service import ModelRuntimeService


class _FakeDoclingParser:
    server_url = "http://127.0.0.1:8211"

    def convert_to_lossless_json(self, file_path: str) -> dict[str, object]:
        return {
            "schema_name": "doc2spec.docling.lossless.v1",
            "pages": [{"page_no": 1}],
            "items": [{"item_type": "TextItem", "text": "sample"}],
            "text_content": "sample",
        }


class _FakePdfRenderer:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def render_to_png_paths(self, pdf_path: str, scale: float = 2.0) -> tuple[object, list[str]]:
        self.calls.append(pdf_path)

        class _TempDir:
            def cleanup(self) -> None:
                return None

        return _TempDir(), ["/tmp/page_1.png", "/tmp/page_2.png"]


class _FakeGlmClient:
    server_url = "http://127.0.0.1:8212"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def recognize_image(self, image_path: str, prompt: str = "Text Recognition:") -> str:
        self.calls.append(image_path)
        return f"ocr:{image_path}"


class _FakeQwenClient:
    server_url = "http://127.0.0.1:8213"


def _make_service() -> tuple[ModelRuntimeService, _FakePdfRenderer, _FakeGlmClient]:
    renderer = _FakePdfRenderer()
    glm_client = _FakeGlmClient()
    service = ModelRuntimeService(
        docling_parser=_FakeDoclingParser(),  # type: ignore[arg-type]
        page_renderer=renderer,  # type: ignore[arg-type]
        glm_ocr_client=glm_client,  # type: ignore[arg-type]
        qwen3_8b_client=_FakeQwenClient(),  # type: ignore[arg-type]
        qwen3_32b_client=_FakeQwenClient(),  # type: ignore[arg-type]
    )
    return service, renderer, glm_client


def test_glm_runtime_recognize_supports_pdf_uploads() -> None:
    service, renderer, glm_client = _make_service()
    upload = UploadFile(file=BytesIO(b"%PDF-1.4"), filename="sample.pdf")

    response = asyncio.run(service.recognize_image(image=upload, prompt="Text Recognition:"))

    assert renderer.calls
    assert glm_client.calls == ["/tmp/page_1.png", "/tmp/page_2.png"]
    assert "ocr:/tmp/page_1.png" in response.text
    assert response.server == "http://127.0.0.1:8212"


def test_glm_runtime_recognize_rejects_unsupported_file_types() -> None:
    service, _, _ = _make_service()
    upload = UploadFile(
        file=BytesIO(b"not-an-image"),
        filename="sample.txt",
        headers={"content-type": "text/plain"},
    )

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(service.recognize_image(image=upload, prompt="Text Recognition:"))

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "GLM-OCR endpoint supports image files or PDF files only."
