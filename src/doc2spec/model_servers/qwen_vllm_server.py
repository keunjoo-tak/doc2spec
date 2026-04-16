from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field
from transformers import AutoTokenizer
from vllm import LLM, SamplingParams
from vllm.sampling_params import StructuredOutputsParams

logger = logging.getLogger(__name__)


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
    """Qwen3 vLLM 전용 FastAPI 서버를 생성한다."""
    model_path = os.getenv("DOC2SPEC_QWEN_VLLM_MODEL_PATH", "/home/a524405/models/qwen3-32b")
    model_label = os.getenv("DOC2SPEC_QWEN_VLLM_MODEL_LABEL", f"{Path(model_path).name}-vllm")
    tensor_parallel_size = int(os.getenv("DOC2SPEC_QWEN_VLLM_TENSOR_PARALLEL_SIZE", "2"))
    gpu_memory_utilization = float(os.getenv("DOC2SPEC_QWEN_VLLM_GPU_MEMORY_UTILIZATION", "0.92"))
    max_model_len = int(os.getenv("DOC2SPEC_QWEN_VLLM_MAX_MODEL_LEN", "32768"))
    dtype = os.getenv("DOC2SPEC_QWEN_VLLM_DTYPE", "auto")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "qwen vllm server startup started model_path=%s tensor_parallel_size=%s gpu_memory_utilization=%s max_model_len=%s dtype=%s",
            model_path,
            tensor_parallel_size,
            gpu_memory_utilization,
            max_model_len,
            dtype,
        )
        tokenizer = AutoTokenizer.from_pretrained(
            model_path,
            trust_remote_code=True,
            local_files_only=True,
        )
        llm = LLM(
            model=model_path,
            tokenizer=model_path,
            trust_remote_code=True,
            tensor_parallel_size=tensor_parallel_size,
            gpu_memory_utilization=gpu_memory_utilization,
            max_model_len=max_model_len,
            dtype=dtype,
        )
        app.state.tokenizer = tokenizer
        app.state.llm = llm
        logger.info("qwen vllm server startup completed model_label=%s", model_label)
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
            "model_path": model_path,
            "server": model_label,
        }

    @app.post("/v1/chat/generate-text", response_model=GenerateTextResponse)
    def generate_text(payload: GenerateTextRequest) -> GenerateTextResponse:
        prompt = _build_chat_prompt(
            tokenizer=app.state.tokenizer,
            messages=[message.model_dump() for message in payload.messages],
            enable_thinking=payload.enable_thinking,
        )
        sampling_params = SamplingParams(
            max_tokens=payload.max_new_tokens,
            temperature=0.2 if not payload.enable_thinking else 0.6,
            top_p=0.8 if not payload.enable_thinking else 0.95,
        )
        outputs = app.state.llm.generate([prompt], sampling_params)
        text = outputs[0].outputs[0].text.strip()
        logger.info(
            "qwen vllm generate_text completed model_label=%s prompt_chars=%s output_chars=%s",
            model_label,
            len(prompt),
            len(text),
        )
        return GenerateTextResponse(text=text)

    @app.post("/v1/chat/generate-json")
    def generate_json(payload: GenerateJsonRequest) -> dict[str, Any]:
        prompt = _build_chat_prompt(
            tokenizer=app.state.tokenizer,
            messages=[
                MessageItem(role="system", content=payload.system_prompt).model_dump(),
                MessageItem(role="user", content=payload.user_prompt).model_dump(),
            ],
            enable_thinking=False,
        )
        sampling_params = SamplingParams(
            max_tokens=payload.max_new_tokens,
            temperature=0.0,
            top_p=1.0,
            structured_outputs=(
                StructuredOutputsParams(json=payload.response_schema)
                if payload.response_schema is not None
                else None
            ),
        )
        outputs = app.state.llm.generate([prompt], sampling_params)
        text = outputs[0].outputs[0].text.strip()
        logger.info(
            "qwen vllm generate_json completed model_label=%s prompt_chars=%s output_chars=%s constrained=%s",
            model_label,
            len(prompt),
            len(text),
            payload.response_schema is not None,
        )
        try:
            return _extract_json_object(text)
        except Exception:
            logger.exception(
                "qwen vllm generate_json parse failed model_label=%s output_chars=%s output_preview=%s",
                model_label,
                len(text),
                text[:2000],
            )
            raise

    @app.post("/v1/tokens/estimate-text", response_model=TokenEstimateResponse)
    def estimate_text(payload: TokenEstimateTextRequest) -> TokenEstimateResponse:
        token_count = len(app.state.tokenizer.encode(payload.text, add_special_tokens=False))
        return TokenEstimateResponse(token_count=token_count)

    @app.post("/v1/tokens/estimate-messages", response_model=TokenEstimateResponse)
    def estimate_messages(payload: TokenEstimateMessagesRequest) -> TokenEstimateResponse:
        tokenized = app.state.tokenizer.apply_chat_template(
            [message.model_dump() for message in payload.messages],
            tokenize=True,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        token_count = len(tokenized) if isinstance(tokenized, list) else len(tokenized[0])
        return TokenEstimateResponse(token_count=token_count)

    return app


def _build_chat_prompt(
    *,
    tokenizer: Any,
    messages: list[dict[str, str]],
    enable_thinking: bool,
) -> str:
    return tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=enable_thinking,
    )


def _extract_json_object(response: str) -> dict[str, Any]:
    cleaned = response.strip()
    if cleaned.startswith("```"):
        lines = [line for line in cleaned.splitlines() if not line.startswith("```")]
        cleaned = "\n".join(lines).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("vLLM 응답에서 JSON 객체를 찾을 수 없다.")
    return json.loads(cleaned[start : end + 1])
