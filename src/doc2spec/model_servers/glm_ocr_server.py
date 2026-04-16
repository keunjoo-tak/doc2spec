from __future__ import annotations

import base64
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from doc2spec.config.settings import get_settings
from doc2spec.infra.llm.client import GlmOcrClient


class OcrRecognizeRequest(BaseModel):
    image_name: str
    image_base64: str
    prompt: str = "Text Recognition:"


class OcrRecognizeResponse(BaseModel):
    image_name: str
    text: str


def create_app() -> FastAPI:
    """GLM-OCR 전용 FastAPI 서버를 생성한다."""
    settings = get_settings()
    client = GlmOcrClient(
        model_path=settings.glm_ocr_model_path,
        device_map=settings.glm_ocr_device_map,
        torch_dtype=settings.model_torch_dtype,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        client.load_processor()
        client.load_model()
        app.state.client = client
        yield

    app = FastAPI(
        title="doc2spec-glm-ocr-server",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "model_path": str(client.model_path),
            "server": "glm_ocr",
        }

    @app.post("/v1/ocr/recognize", response_model=OcrRecognizeResponse)
    def recognize(payload: OcrRecognizeRequest) -> OcrRecognizeResponse:
        tmp_dir = Path("/tmp/doc2spec_glm_server")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        image_path = tmp_dir / payload.image_name
        image_path.write_bytes(base64.b64decode(payload.image_base64))
        text = app.state.client.recognize_image(str(image_path), prompt=payload.prompt)
        return OcrRecognizeResponse(image_name=payload.image_name, text=text)

    return app
