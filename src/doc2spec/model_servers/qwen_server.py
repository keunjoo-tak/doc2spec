from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field

from doc2spec.config.settings import get_settings
from doc2spec.infra.llm.client import Qwen3Client


class MessageItem(BaseModel):
    role: str
    content: str


class GenerateTextRequest(BaseModel):
    messages: list[MessageItem]
    max_new_tokens: int = 1024
    enable_thinking: bool = False


class GenerateTextResponse(BaseModel):
    text: str


class GenerateJsonRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    max_new_tokens: int = 1024
    response_schema: dict[str, Any] | None = None


class TokenEstimateTextRequest(BaseModel):
    text: str


class TokenEstimateMessagesRequest(BaseModel):
    messages: list[MessageItem]


class TokenEstimateResponse(BaseModel):
    token_count: int = Field(ge=0)


def create_app() -> FastAPI:
    """Qwen3 전용 FastAPI 서버를 생성한다."""
    settings = get_settings()
    model_path = os.getenv("DOC2SPEC_QWEN_SERVER_MODEL_PATH", settings.qwen3_model_path)
    model_label = os.getenv("DOC2SPEC_QWEN_SERVER_MODEL_LABEL", Path(model_path).name)
    client = Qwen3Client(
        model_path=model_path,
        device_map=settings.qwen3_device_map,
        torch_dtype=settings.model_torch_dtype,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        client.load_tokenizer()
        client.load_model()
        app.state.client = client
        yield

    app = FastAPI(
        title=f"doc2spec-{model_label}-server",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "model_path": str(client.model_path),
            "server": str(model_label),
        }

    @app.post("/v1/chat/generate-text", response_model=GenerateTextResponse)
    def generate_text(payload: GenerateTextRequest) -> GenerateTextResponse:
        text = app.state.client.generate_text(
            messages=[message.model_dump() for message in payload.messages],
            max_new_tokens=payload.max_new_tokens,
            enable_thinking=payload.enable_thinking,
        )
        return GenerateTextResponse(text=text)

    @app.post("/v1/chat/generate-json")
    def generate_json(payload: GenerateJsonRequest) -> dict:
        return app.state.client.generate_json(
            system_prompt=payload.system_prompt,
            user_prompt=payload.user_prompt,
            max_new_tokens=payload.max_new_tokens,
            response_schema=payload.response_schema,
        )

    @app.post("/v1/tokens/estimate-text", response_model=TokenEstimateResponse)
    def estimate_text(payload: TokenEstimateTextRequest) -> TokenEstimateResponse:
        return TokenEstimateResponse(token_count=app.state.client.estimate_tokens(payload.text))

    @app.post("/v1/tokens/estimate-messages", response_model=TokenEstimateResponse)
    def estimate_messages(payload: TokenEstimateMessagesRequest) -> TokenEstimateResponse:
        return TokenEstimateResponse(
            token_count=app.state.client.estimate_message_tokens(
                [message.model_dump() for message in payload.messages]
            )
        )

    return app
