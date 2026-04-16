import base64
import json
from pathlib import Path
from typing import Any, Callable, Protocol, TypeVar
from urllib import request

import torch
from pydantic import BaseModel, ValidationError
from transformers import AutoConfig, AutoModelForCausalLM, AutoModelForImageTextToText, AutoProcessor
from transformers import AutoTokenizer

TValidated = TypeVar("TValidated", bound=BaseModel)


class LLMClient(Protocol):
    """후속 모델 연동을 위한 최소 인터페이스."""

    async def generate_structured_output(self, prompt: str) -> dict[str, object]:
        """구조화 응답을 생성한다."""


class LocalModelAdapter:
    """로컬 Hugging Face 모델 공통 어댑터."""

    def __init__(
        self,
        model_path: str,
        trust_remote_code: bool = True,
        device_map: str = "auto",
        torch_dtype: str = "auto",
        server_url: str | None = None,
    ) -> None:
        self._model_path = Path(model_path)
        self._trust_remote_code = trust_remote_code
        self._device_map = device_map
        self._torch_dtype = torch_dtype
        self._server_url = server_url.rstrip("/") if server_url else None

    @property
    def model_path(self) -> Path:
        """모델 경로를 반환한다."""
        return self._model_path

    @property
    def device_map(self) -> str:
        """모델 device map을 반환한다."""
        return self._device_map

    @property
    def server_url(self) -> str | None:
        """원격 모델 서버 URL을 반환한다."""
        return self._server_url

    @property
    def uses_server(self) -> bool:
        """원격 서버 모드 여부를 반환한다."""
        return self._server_url is not None

    def resolve_torch_dtype(self) -> Any:
        """문자열 torch dtype 설정을 실제 dtype으로 변환한다."""
        if self._torch_dtype == "auto":
            return "auto"
        return getattr(torch, self._torch_dtype)

    def validate(self) -> None:
        """모델 경로가 유효한지 확인한다."""
        if self.uses_server:
            return
        if not self._model_path.exists():
            raise FileNotFoundError(f"모델 경로를 찾을 수 없다: {self._model_path}")
        if not self._model_path.is_dir():
            raise NotADirectoryError(f"모델 경로가 디렉터리가 아니다: {self._model_path}")

    def load_config(self) -> Any:
        """모델 설정만 먼저 읽어 경로와 포맷을 검증한다."""
        self.validate()
        return AutoConfig.from_pretrained(
            self._model_path,
            trust_remote_code=self._trust_remote_code,
            local_files_only=True,
        )

    def _post_json(self, endpoint: str, payload: dict[str, Any], timeout: int = 1200) -> dict[str, Any]:
        """원격 모델 서버에 JSON 요청을 전송한다."""
        if not self._server_url:
            raise RuntimeError("원격 서버 URL이 설정되지 않았다.")
        body = json.dumps(payload).encode("utf-8")
        http_request = request.Request(
            f"{self._server_url}{endpoint}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with request.urlopen(http_request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))


class GlmOcrClient(LocalModelAdapter):
    """GLM-OCR 로컬 어댑터."""

    def __init__(
        self,
        model_path: str,
        device_map: str = "auto",
        torch_dtype: str = "auto",
        server_url: str | None = None,
    ) -> None:
        super().__init__(
            model_path=model_path,
            trust_remote_code=True,
            device_map=device_map,
            torch_dtype=torch_dtype,
            server_url=server_url,
        )
        self._processor: Any | None = None
        self._model: Any | None = None

    def load_processor(self) -> Any:
        """GLM-OCR processor를 지연 로드한다."""
        if self._processor is None:
            self._processor = AutoProcessor.from_pretrained(
                self.model_path,
                trust_remote_code=True,
                local_files_only=True,
            )
        return self._processor

    def load_model(self) -> Any:
        """GLM-OCR 모델을 지연 로드한다."""
        if self._model is None:
            self._model = AutoModelForImageTextToText.from_pretrained(
                self.model_path,
                trust_remote_code=True,
                local_files_only=True,
                device_map=self.device_map,
                torch_dtype=self.resolve_torch_dtype(),
            )
        return self._model

    def recognize_image(self, image_path: str, prompt: str = "Text Recognition:") -> str:
        """이미지에서 텍스트를 인식한다."""
        if self.uses_server:
            payload = self._post_json(
                "/v1/ocr/recognize",
                {
                    "image_name": Path(image_path).name,
                    "image_base64": base64.b64encode(Path(image_path).read_bytes()).decode("utf-8"),
                    "prompt": prompt,
                },
            )
            return str(payload["text"])

        processor = self.load_processor()
        model = self.load_model()
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "url": image_path},
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        inputs = processor.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_dict=True,
            return_tensors="pt",
        )
        if hasattr(model, "device"):
            inputs = inputs.to(model.device)
        inputs.pop("token_type_ids", None)
        generated_ids = model.generate(**inputs, max_new_tokens=4096)
        prompt_length = inputs["input_ids"].shape[1]
        return processor.decode(
            generated_ids[0][prompt_length:],
            skip_special_tokens=True,
        ).strip()

    async def generate_structured_output(self, prompt: str) -> dict[str, object]:
        """초기 단계에서는 실제 OCR 호출 대신 요청 정보를 반환한다."""
        config = self.load_config()
        return {
            "model_family": "glm_ocr",
            "model_type": getattr(config, "model_type", "unknown"),
            "prompt": prompt,
        }


class Qwen3Client(LocalModelAdapter):
    """Qwen3 로컬 어댑터."""

    def __init__(
        self,
        model_path: str,
        device_map: str = "auto",
        torch_dtype: str = "auto",
        server_url: str | None = None,
    ) -> None:
        super().__init__(
            model_path=model_path,
            trust_remote_code=True,
            device_map=device_map,
            torch_dtype=torch_dtype,
            server_url=server_url,
        )
        self._tokenizer: Any | None = None
        self._model: Any | None = None

    def load_tokenizer(self) -> Any:
        """Qwen3 tokenizer를 지연 로드한다."""
        if self._tokenizer is None:
            self._tokenizer = AutoTokenizer.from_pretrained(
                self.model_path,
                trust_remote_code=True,
                local_files_only=True,
            )
        return self._tokenizer

    def load_model(self) -> Any:
        """Qwen3 모델을 지연 로드한다."""
        if self._model is None:
            self._model = AutoModelForCausalLM.from_pretrained(
                self.model_path,
                trust_remote_code=True,
                local_files_only=True,
                device_map=self.device_map,
                torch_dtype=self.resolve_torch_dtype(),
            )
        return self._model

    def generate_text(
        self,
        messages: list[dict[str, str]],
        max_new_tokens: int = 1024,
        enable_thinking: bool = False,
    ) -> str:
        """Qwen3로 텍스트를 생성한다."""
        if self.uses_server:
            payload = self._post_json(
                "/v1/chat/generate-text",
                {
                    "messages": messages,
                    "max_new_tokens": max_new_tokens,
                    "enable_thinking": enable_thinking,
                },
            )
            return str(payload["text"])

        tokenizer = self.load_tokenizer()
        model = self.load_model()
        templated = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=enable_thinking,
        )
        model_inputs = tokenizer([templated], return_tensors="pt")
        if hasattr(model, "device"):
            model_inputs = model_inputs.to(model.device)
        generated_ids = model.generate(
            **model_inputs,
            max_new_tokens=max_new_tokens,
            temperature=0.2 if not enable_thinking else 0.6,
            top_p=0.8 if not enable_thinking else 0.95,
        )
        output_ids = generated_ids[0][len(model_inputs.input_ids[0]) :].tolist()
        return tokenizer.decode(output_ids, skip_special_tokens=True).strip()

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_new_tokens: int = 1024,
        response_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Qwen3 응답에서 JSON을 추출한다."""
        if self.uses_server:
            payload: dict[str, Any] = {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "max_new_tokens": max_new_tokens,
            }
            if response_schema is not None:
                payload["response_schema"] = response_schema
            return self._post_json("/v1/chat/generate-json", payload)

        response = self.generate_text(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_new_tokens=max_new_tokens,
            enable_thinking=False,
        )
        return self._extract_json_object(response)

    def generate_validated_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any],
        response_model: type[TValidated],
        max_new_tokens: int = 1024,
        max_retries: int = 2,
    ) -> TValidated:
        """JSON schema와 Pydantic validation을 함께 적용해 재시도한다."""
        current_user_prompt = user_prompt
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            payload = self.generate_json(
                system_prompt=system_prompt,
                user_prompt=current_user_prompt,
                max_new_tokens=max_new_tokens,
                response_schema=response_schema,
            )
            try:
                return response_model.model_validate(payload)
            except ValidationError as exc:
                last_error = exc
                if attempt >= max_retries:
                    break
                current_user_prompt = (
                    f"{user_prompt}\n\n"
                    "[Retry Instruction]\n"
                    "The previous response did not satisfy the required schema or validation constraints.\n"
                    "Return a corrected JSON object only.\n"
                    f"ValidationError: {exc.errors()}\n"
                )
        if last_error is None:
            raise ValueError("Qwen3 validated JSON generation failed without a concrete error.")
        raise last_error

    async def generate_structured_output(self, prompt: str) -> dict[str, object]:
        """초기 단계에서는 실제 생성 대신 요청 정보를 반환한다."""
        config = self.load_config()
        return {
            "model_family": "qwen3",
            "model_type": getattr(config, "model_type", "unknown"),
            "prompt": prompt,
        }

    def estimate_tokens(self, text: str) -> int:
        """텍스트 토큰 수를 근사 계산한다."""
        if self.uses_server:
            payload = self._post_json(
                "/v1/tokens/estimate-text",
                {"text": text},
                timeout=60,
            )
            return int(payload["token_count"])
        tokenizer = self.load_tokenizer()
        try:
            return len(tokenizer.encode(text, add_special_tokens=False))
        except Exception:
            return max(1, len(text) // 4)

    def estimate_message_tokens(self, messages: list[dict[str, str]]) -> int:
        """채팅 메시지 기준 입력 토큰 수를 근사 계산한다."""
        if self.uses_server:
            payload = self._post_json(
                "/v1/tokens/estimate-messages",
                {"messages": messages},
                timeout=60,
            )
            return int(payload["token_count"])
        tokenizer = self.load_tokenizer()
        try:
            tokenized = tokenizer.apply_chat_template(
                messages,
                tokenize=True,
                add_generation_prompt=True,
                enable_thinking=False,
            )
            if isinstance(tokenized, list):
                return len(tokenized)
        except Exception:
            pass
        combined = "\n".join(message.get("content", "") for message in messages)
        return self.estimate_tokens(combined)

    def _extract_json_object(self, response: str) -> dict[str, Any]:
        """모델 응답에서 JSON 객체를 추출한다."""
        cleaned = response.strip()
        if cleaned.startswith("```"):
            lines = [line for line in cleaned.splitlines() if not line.startswith("```")]
            cleaned = "\n".join(lines).strip()
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end < start:
            raise ValueError("Qwen3 응답에서 JSON 객체를 찾을 수 없다.")
        return json.loads(cleaned[start : end + 1])
