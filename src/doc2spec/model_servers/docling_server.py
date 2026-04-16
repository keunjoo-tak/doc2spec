from __future__ import annotations

import base64
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from doc2spec.config.settings import get_settings
from doc2spec.infra.document.docling_parser import DoclingParser


class MarkdownConvertRequest(BaseModel):
    file_name: str
    file_base64: str


class MarkdownConvertResponse(BaseModel):
    file_name: str
    markdown: str


class LosslessJsonConvertResponse(BaseModel):
    file_name: str
    lossless_json: dict[str, object]


def create_app() -> FastAPI:
    """Docling 전용 FastAPI 서버를 생성한다."""
    settings = get_settings()
    parser = DoclingParser(artifacts_path=settings.docling_artifacts_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        parser.get_converter()
        app.state.parser = parser
        yield

    app = FastAPI(
        title="doc2spec-docling-server",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "artifacts_path": str(parser.artifacts_path),
            "server": "docling",
        }

    @app.post("/v1/convert/markdown", response_model=MarkdownConvertResponse)
    def convert_markdown(payload: MarkdownConvertRequest) -> MarkdownConvertResponse:
        tmp_dir = Path("/tmp/doc2spec_docling_server")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        target = tmp_dir / payload.file_name
        target.write_bytes(base64.b64decode(payload.file_base64))
        markdown = app.state.parser.convert_to_markdown(str(target))
        return MarkdownConvertResponse(file_name=payload.file_name, markdown=markdown)

    @app.post("/v1/convert/lossless-json", response_model=LosslessJsonConvertResponse)
    def convert_lossless_json(payload: MarkdownConvertRequest) -> LosslessJsonConvertResponse:
        tmp_dir = Path("/tmp/doc2spec_docling_server")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        target = tmp_dir / payload.file_name
        target.write_bytes(base64.b64decode(payload.file_base64))
        lossless_json = app.state.parser.convert_to_lossless_json(str(target))
        return LosslessJsonConvertResponse(file_name=payload.file_name, lossless_json=lossless_json)

    return app
