from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """애플리케이션 설정."""

    app_name: str = Field(default="doc2spec")
    environment: str = Field(default="local")
    debug: bool = Field(default=False)
    database_url: str = Field(
        default="postgresql+psycopg://postgres:00000000@node.hd-aic.com:30207/postgres"
    )
    models_root: str = Field(default="/home/a524405/models")
    docling_artifacts_path: str = Field(default="/home/a524405/models/docling")
    glm_ocr_model_path: str = Field(default="/home/a524405/models/glm-ocr")
    qwen3_model_path: str = Field(default="/home/a524405/models/qwen3-8b")
    qwen3_32b_model_path: str = Field(default="/home/a524405/models/qwen3-32b")
    docling_server_url: str | None = Field(default=None)
    glm_ocr_server_url: str | None = Field(default=None)
    qwen3_server_url: str | None = Field(default=None)
    qwen3_8b_server_url: str | None = Field(default="http://127.0.0.1:8213")
    qwen3_32b_server_url: str | None = Field(default="http://127.0.0.1:8214")
    use_offline_models: bool = Field(default=True)
    format_prompt_path: str = Field(default="/home/a524405/doc2spec/format_prompt.txt")
    sample_data_dir: str = Field(default="/home/a524405/doc2spec/sample_data")
    enable_glm_ocr_fallback: bool = Field(default=True)
    document_text_min_length: int = Field(default=400)
    qwen3_max_input_tokens: int = Field(default=12000)
    qwen3_max_new_tokens: int = Field(default=4096)
    qwen3_max_parallel_calls: int = Field(default=3)
    glm_ocr_device_map: str = Field(default="auto")
    qwen3_device_map: str = Field(default="auto")
    model_torch_dtype: str = Field(default="auto")

    model_config = SettingsConfigDict(
        env_prefix="DOC2SPEC_",
        env_file=".env",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """캐시된 설정 객체를 반환한다."""
    return Settings()
