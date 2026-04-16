from doc2spec.config.dependencies import (
    get_docling_parser,
    get_glm_ocr_client,
    get_qwen3_client,
    validate_runtime_dependencies,
)


def test_runtime_dependency_factories_return_local_adapters() -> None:
    parser = get_docling_parser()
    glm_ocr = get_glm_ocr_client()
    qwen3 = get_qwen3_client()

    assert parser.artifacts_path.exists()
    assert glm_ocr.model_path.exists()
    assert qwen3.model_path.exists()


def test_validate_runtime_dependencies_succeeds() -> None:
    validate_runtime_dependencies()

