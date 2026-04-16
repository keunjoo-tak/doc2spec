from __future__ import annotations

import logging
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import HTTPException
from fastapi import UploadFile

from doc2spec.domain.model_runtime.models import (
    DoclingConvertResponse,
    DoclingLosslessJsonResponse,
    GlmOcrRecognizeResponse,
    QwenEstimateMessagesRequest,
    QwenEstimateTextRequest,
    QwenGenerateJsonRequest,
    QwenGenerateJsonResponse,
    QwenGenerateTextRequest,
    QwenGenerateTextResponse,
    QwenTokenEstimateResponse,
)
from doc2spec.infra.document.pdf_renderer import PdfPageRenderer
from doc2spec.infra.document.docling_parser import DoclingParser
from doc2spec.infra.llm.client import GlmOcrClient, Qwen3Client


class ModelRuntimeService:
    """모델별 기능 벤치마크용 서비스."""

    def __init__(
        self,
        *,
        docling_parser: DoclingParser,
        page_renderer: PdfPageRenderer,
        glm_ocr_client: GlmOcrClient,
        qwen3_8b_client: Qwen3Client,
        qwen3_32b_client: Qwen3Client,
    ) -> None:
        self._docling_parser = docling_parser
        self._page_renderer = page_renderer
        self._glm_ocr_client = glm_ocr_client
        self._qwen3_8b_client = qwen3_8b_client
        self._qwen3_32b_client = qwen3_32b_client
        self._logger = logging.getLogger(__name__)

    async def convert_markdown(self, file: UploadFile) -> DoclingConvertResponse:
        start = time.perf_counter()
        self._logger.info("model-runtime docling convert started file=%s", file.filename)
        with TemporaryDirectory(prefix="doc2spec_docling_bench_") as temp_dir:
            target = Path(temp_dir) / (file.filename or "unnamed.pdf")
            target.write_bytes(await file.read())
            markdown = self._docling_parser.convert_to_markdown(str(target))
        elapsed_ms = (time.perf_counter() - start) * 1000
        self._logger.info(
            "model-runtime docling convert completed file=%s elapsed_ms=%.2f markdown_chars=%s",
            file.filename,
            elapsed_ms,
            len(markdown),
        )
        return DoclingConvertResponse(
            server=self._docling_parser.server_url or "in-process",
            file_name=file.filename or "unnamed.pdf",
            markdown=markdown,
            elapsed_ms=elapsed_ms,
        )

    async def convert_lossless_json(self, file: UploadFile) -> DoclingLosslessJsonResponse:
        start = time.perf_counter()
        self._logger.info("model-runtime docling lossless json convert started file=%s", file.filename)
        with TemporaryDirectory(prefix="doc2spec_docling_json_bench_") as temp_dir:
            target = Path(temp_dir) / (file.filename or "unnamed.pdf")
            target.write_bytes(await file.read())
            lossless_json = self._docling_parser.convert_to_lossless_json(str(target))
        elapsed_ms = (time.perf_counter() - start) * 1000
        self._logger.info(
            "model-runtime docling lossless json convert completed file=%s elapsed_ms=%.2f item_count=%s",
            file.filename,
            elapsed_ms,
            len(lossless_json.get("items", [])),
        )
        return DoclingLosslessJsonResponse(
            server=self._docling_parser.server_url or "in-process",
            file_name=file.filename or "unnamed.pdf",
            lossless_json=lossless_json,
            elapsed_ms=elapsed_ms,
        )

    async def recognize_image(
        self,
        *,
        image: UploadFile,
        prompt: str,
    ) -> GlmOcrRecognizeResponse:
        start = time.perf_counter()
        self._logger.info("model-runtime glm recognize started file=%s prompt=%s", image.filename, prompt)
        with TemporaryDirectory(prefix="doc2spec_glm_bench_") as temp_dir:
            target = Path(temp_dir) / (image.filename or "unnamed")
            target.write_bytes(await image.read())
            if self._is_pdf_upload(image, target):
                self._logger.info("model-runtime glm recognize treating upload as pdf file=%s", image.filename)
                temp_render_dir, image_paths = self._page_renderer.render_to_png_paths(str(target))
                try:
                    page_texts = [
                        self._glm_ocr_client.recognize_image(image_path, prompt=prompt)
                        for image_path in image_paths
                    ]
                finally:
                    temp_render_dir.cleanup()
                text = "\n\n".join(page_texts)
            else:
                if not self._is_supported_image_upload(image, target):
                    self._logger.info("model-runtime glm recognize rejected unsupported file=%s", image.filename)
                    raise HTTPException(
                        status_code=400,
                        detail="GLM-OCR endpoint supports image files or PDF files only.",
                    )
                text = self._glm_ocr_client.recognize_image(str(target), prompt=prompt)
        elapsed_ms = (time.perf_counter() - start) * 1000
        self._logger.info(
            "model-runtime glm recognize completed file=%s elapsed_ms=%.2f text_chars=%s",
            image.filename,
            elapsed_ms,
            len(text),
        )
        return GlmOcrRecognizeResponse(
            server=self._glm_ocr_client.server_url or "in-process",
            image_name=image.filename or "unnamed.png",
            text=text,
            elapsed_ms=elapsed_ms,
        )

    def _is_pdf_upload(self, upload: UploadFile, path: Path) -> bool:
        content_type = (upload.content_type or "").lower()
        return path.suffix.lower() == ".pdf" or content_type == "application/pdf"

    def _is_supported_image_upload(self, upload: UploadFile, path: Path) -> bool:
        content_type = (upload.content_type or "").lower()
        if content_type.startswith("image/"):
            return True
        return path.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}

    def generate_text(self, model_name: str, request: QwenGenerateTextRequest) -> QwenGenerateTextResponse:
        client = self._resolve_qwen_client(model_name)
        start = time.perf_counter()
        self._logger.info(
            "model-runtime qwen generate_text started model_name=%s message_count=%s max_new_tokens=%s",
            model_name,
            len(request.messages),
            request.max_new_tokens,
        )
        text = client.generate_text(
            messages=[message.model_dump() for message in request.messages],
            max_new_tokens=request.max_new_tokens,
            enable_thinking=request.enable_thinking,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        self._logger.info(
            "model-runtime qwen generate_text completed model_name=%s elapsed_ms=%.2f text_chars=%s",
            model_name,
            elapsed_ms,
            len(text),
        )
        return QwenGenerateTextResponse(
            server=client.server_url or "in-process",
            model_name=model_name,
            text=text,
            elapsed_ms=elapsed_ms,
        )

    def generate_json(self, model_name: str, request: QwenGenerateJsonRequest) -> QwenGenerateJsonResponse:
        client = self._resolve_qwen_client(model_name)
        start = time.perf_counter()
        self._logger.info(
            "model-runtime qwen generate_json started model_name=%s max_new_tokens=%s system_chars=%s user_chars=%s",
            model_name,
            request.max_new_tokens,
            len(request.system_prompt),
            len(request.user_prompt),
        )
        payload = client.generate_json(
            system_prompt=request.system_prompt,
            user_prompt=request.user_prompt,
            max_new_tokens=request.max_new_tokens,
            response_schema=request.response_schema,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        self._logger.info(
            "model-runtime qwen generate_json completed model_name=%s elapsed_ms=%.2f payload_keys=%s",
            model_name,
            elapsed_ms,
            list(payload.keys()),
        )
        return QwenGenerateJsonResponse(
            server=client.server_url or "in-process",
            model_name=model_name,
            payload=payload,
            elapsed_ms=elapsed_ms,
        )

    def estimate_text_tokens(
        self,
        model_name: str,
        request: QwenEstimateTextRequest,
    ) -> QwenTokenEstimateResponse:
        client = self._resolve_qwen_client(model_name)
        start = time.perf_counter()
        self._logger.info(
            "model-runtime qwen estimate_text_tokens started model_name=%s text_chars=%s",
            model_name,
            len(request.text),
        )
        token_count = client.estimate_tokens(request.text)
        elapsed_ms = (time.perf_counter() - start) * 1000
        self._logger.info(
            "model-runtime qwen estimate_text_tokens completed model_name=%s elapsed_ms=%.2f token_count=%s",
            model_name,
            elapsed_ms,
            token_count,
        )
        return QwenTokenEstimateResponse(
            server=client.server_url or "in-process",
            model_name=model_name,
            token_count=token_count,
            elapsed_ms=elapsed_ms,
        )

    def estimate_message_tokens(
        self,
        model_name: str,
        request: QwenEstimateMessagesRequest,
    ) -> QwenTokenEstimateResponse:
        client = self._resolve_qwen_client(model_name)
        start = time.perf_counter()
        self._logger.info(
            "model-runtime qwen estimate_message_tokens started model_name=%s message_count=%s",
            model_name,
            len(request.messages),
        )
        token_count = client.estimate_message_tokens(
            [message.model_dump() for message in request.messages]
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        self._logger.info(
            "model-runtime qwen estimate_message_tokens completed model_name=%s elapsed_ms=%.2f token_count=%s",
            model_name,
            elapsed_ms,
            token_count,
        )
        return QwenTokenEstimateResponse(
            server=client.server_url or "in-process",
            model_name=model_name,
            token_count=token_count,
            elapsed_ms=elapsed_ms,
        )

    def _resolve_qwen_client(self, model_name: str) -> Qwen3Client:
        if model_name == "qwen3-8b":
            return self._qwen3_8b_client
        if model_name == "qwen3-32b":
            return self._qwen3_32b_client
        raise ValueError(f"지원하지 않는 Qwen 모델 이름이다: {model_name}")
