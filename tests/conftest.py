import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True, scope="session")
def configure_test_database() -> None:
    test_db_path = Path("/tmp/doc2spec_test.sqlite3")
    if test_db_path.exists():
        test_db_path.unlink()
    os.environ["DOC2SPEC_DATABASE_URL"] = f"sqlite+pysqlite:///{test_db_path}"
    os.environ["DOC2SPEC_ENABLE_GLM_OCR_FALLBACK"] = "false"
    os.environ["DOC2SPEC_QWEN3_DEVICE_MAP"] = "cpu"
    os.environ["DOC2SPEC_GLM_OCR_DEVICE_MAP"] = "cpu"
    from doc2spec.config.dependencies import initialize_database, reset_dependency_caches

    reset_dependency_caches()
    initialize_database()
    yield
    if test_db_path.exists():
        test_db_path.unlink()
