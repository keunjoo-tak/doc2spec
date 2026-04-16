from typing import Any

from pydantic import BaseModel, Field


class ModelMessage(BaseModel):
    """Qwen 채팅 메시지."""

    role: str
    content: str


class QwenGenerateTextRequest(BaseModel):
    """Qwen 텍스트 생성 요청."""

    messages: list[ModelMessage]
    max_new_tokens: int = 1024
    enable_thinking: bool = False


class QwenGenerateJsonRequest(BaseModel):
    """Qwen JSON 생성 요청."""

    system_prompt: str
    user_prompt: str
    max_new_tokens: int = 1024
    response_schema: dict[str, Any] | None = None


class QwenEstimateTextRequest(BaseModel):
    """Qwen 텍스트 토큰 계산 요청."""

    text: str


class QwenEstimateMessagesRequest(BaseModel):
    """Qwen 메시지 토큰 계산 요청."""

    messages: list[ModelMessage]


class ModelCallMetadata(BaseModel):
    """모델 호출 메타데이터."""

    server: str
    model_name: str
    elapsed_ms: float = Field(ge=0)


class DoclingConvertResponse(BaseModel):
    """Docling 변환 응답."""

    server: str
    model_name: str = "docling"
    elapsed_ms: float = Field(ge=0)
    file_name: str
    markdown: str


class DoclingLosslessJsonResponse(BaseModel):
    """Docling lossless JSON 변환 응답."""

    server: str
    model_name: str = "docling"
    elapsed_ms: float = Field(ge=0)
    file_name: str
    lossless_json: dict[str, Any]


class GlmOcrRecognizeResponse(BaseModel):
    """GLM-OCR 인식 응답."""

    server: str
    model_name: str = "glm_ocr"
    elapsed_ms: float = Field(ge=0)
    image_name: str
    text: str


class QwenGenerateTextResponse(BaseModel):
    """Qwen 텍스트 생성 응답."""

    server: str
    model_name: str
    elapsed_ms: float = Field(ge=0)
    text: str


class QwenGenerateJsonResponse(BaseModel):
    """Qwen JSON 생성 응답."""

    server: str
    model_name: str
    elapsed_ms: float = Field(ge=0)
    payload: dict[str, Any]


class QwenTokenEstimateResponse(BaseModel):
    """Qwen 토큰 계산 응답."""

    server: str
    model_name: str
    elapsed_ms: float = Field(ge=0)
    token_count: int = Field(ge=0)
