import asyncio

from doc2spec.infra.llm.client import GlmOcrClient, Qwen3Client


def test_glm_ocr_client_loads_local_config() -> None:
    client = GlmOcrClient("/home/a524405/models/glm-ocr")

    config = client.load_config()

    assert config.model_type == "glm_ocr"


def test_qwen3_client_loads_local_config() -> None:
    client = Qwen3Client("/home/a524405/models/qwen3-8b")

    config = client.load_config()

    assert config.model_type == "qwen3"


def test_local_clients_return_metadata_payload() -> None:
    glm_payload = asyncio.run(GlmOcrClient("/home/a524405/models/glm-ocr").generate_structured_output("x"))
    qwen_payload = asyncio.run(Qwen3Client("/home/a524405/models/qwen3-8b").generate_structured_output("y"))

    assert glm_payload["model_family"] == "glm_ocr"
    assert qwen_payload["model_family"] == "qwen3"
