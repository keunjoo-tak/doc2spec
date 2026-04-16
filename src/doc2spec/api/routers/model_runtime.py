from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, UploadFile

from doc2spec.config.dependencies import get_model_runtime_service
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
from doc2spec.workflows.model_runtime.service import ModelRuntimeService

router = APIRouter()


@router.post(
    "/api/v1/model-runtime/docling/convert-markdown",
    response_model=DoclingConvertResponse,
    tags=["model-runtime"],
)
async def convert_markdown(
    file: Annotated[
        UploadFile,
        File(..., description="Docling 변환 성능을 측정할 PDF 파일"),
    ],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> DoclingConvertResponse:
    """Docling Markdown 변환을 독립 실행한다."""
    return await service.convert_markdown(file)


@router.post(
    "/api/v1/model-runtime/docling/convert-lossless-json",
    response_model=DoclingLosslessJsonResponse,
    tags=["model-runtime"],
)
async def convert_lossless_json(
    file: Annotated[
        UploadFile,
        File(..., description="Docling lossless JSON 변환 성능을 측정할 PDF 파일"),
    ],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> DoclingLosslessJsonResponse:
    """Docling lossless JSON 변환을 독립 실행한다."""
    return await service.convert_lossless_json(file)


@router.post(
    "/api/v1/model-runtime/glm-ocr/recognize",
    response_model=GlmOcrRecognizeResponse,
    tags=["model-runtime"],
)
async def recognize_image(
    image: Annotated[
        UploadFile,
        File(..., description="GLM-OCR 성능을 측정할 이미지 파일"),
    ],
    prompt: Annotated[
        str,
        Form(description="OCR 지시 프롬프트"),
    ] = "Text Recognition:",
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> GlmOcrRecognizeResponse:
    """GLM-OCR 이미지 인식을 독립 실행한다."""
    return await service.recognize_image(image=image, prompt=prompt)


@router.post(
    "/api/v1/model-runtime/qwen3-8b/generate-text",
    response_model=QwenGenerateTextResponse,
    tags=["model-runtime"],
)
def qwen3_8b_generate_text(
    request: Annotated[QwenGenerateTextRequest, Body(...)],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> QwenGenerateTextResponse:
    """Qwen3 8B 텍스트 생성을 독립 실행한다."""
    return service.generate_text("qwen3-8b", request)


@router.post(
    "/api/v1/model-runtime/qwen3-8b/generate-json",
    response_model=QwenGenerateJsonResponse,
    tags=["model-runtime"],
)
def qwen3_8b_generate_json(
    request: Annotated[QwenGenerateJsonRequest, Body(...)],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> QwenGenerateJsonResponse:
    """Qwen3 8B JSON 생성을 독립 실행한다."""
    return service.generate_json("qwen3-8b", request)


@router.post(
    "/api/v1/model-runtime/qwen3-8b/estimate-text-tokens",
    response_model=QwenTokenEstimateResponse,
    tags=["model-runtime"],
)
def qwen3_8b_estimate_text_tokens(
    request: Annotated[QwenEstimateTextRequest, Body(...)],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> QwenTokenEstimateResponse:
    """Qwen3 8B 텍스트 토큰 수를 계산한다."""
    return service.estimate_text_tokens("qwen3-8b", request)


@router.post(
    "/api/v1/model-runtime/qwen3-8b/estimate-message-tokens",
    response_model=QwenTokenEstimateResponse,
    tags=["model-runtime"],
)
def qwen3_8b_estimate_message_tokens(
    request: Annotated[QwenEstimateMessagesRequest, Body(...)],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> QwenTokenEstimateResponse:
    """Qwen3 8B 채팅 메시지 토큰 수를 계산한다."""
    return service.estimate_message_tokens("qwen3-8b", request)


@router.post(
    "/api/v1/model-runtime/qwen3-32b/generate-text",
    response_model=QwenGenerateTextResponse,
    tags=["model-runtime"],
)
def qwen3_32b_generate_text(
    request: Annotated[QwenGenerateTextRequest, Body(...)],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> QwenGenerateTextResponse:
    """Qwen3 32B 텍스트 생성을 독립 실행한다."""
    return service.generate_text("qwen3-32b", request)


@router.post(
    "/api/v1/model-runtime/qwen3-32b/generate-json",
    response_model=QwenGenerateJsonResponse,
    tags=["model-runtime"],
)
def qwen3_32b_generate_json(
    request: Annotated[QwenGenerateJsonRequest, Body(...)],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> QwenGenerateJsonResponse:
    """Qwen3 32B JSON 생성을 독립 실행한다."""
    return service.generate_json("qwen3-32b", request)


@router.post(
    "/api/v1/model-runtime/qwen3-32b/estimate-text-tokens",
    response_model=QwenTokenEstimateResponse,
    tags=["model-runtime"],
)
def qwen3_32b_estimate_text_tokens(
    request: Annotated[QwenEstimateTextRequest, Body(...)],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> QwenTokenEstimateResponse:
    """Qwen3 32B 텍스트 토큰 수를 계산한다."""
    return service.estimate_text_tokens("qwen3-32b", request)


@router.post(
    "/api/v1/model-runtime/qwen3-32b/estimate-message-tokens",
    response_model=QwenTokenEstimateResponse,
    tags=["model-runtime"],
)
def qwen3_32b_estimate_message_tokens(
    request: Annotated[QwenEstimateMessagesRequest, Body(...)],
    service: ModelRuntimeService = Depends(get_model_runtime_service),
) -> QwenTokenEstimateResponse:
    """Qwen3 32B 채팅 메시지 토큰 수를 계산한다."""
    return service.estimate_message_tokens("qwen3-32b", request)
