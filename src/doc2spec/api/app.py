import logging
import time

from fastapi import FastAPI
from fastapi import Request
from fastapi.openapi.utils import get_openapi

from doc2spec.api.routers.cases import router as cases_router
from doc2spec.api.routers.extractions import router as extractions_router
from doc2spec.api.routers.model_runtime import router as model_runtime_router
from doc2spec.api.routers.rules import router as rules_router
from doc2spec.config.dependencies import initialize_database
from doc2spec.config.logging import configure_logging

logger = logging.getLogger(__name__)


def _patch_file_upload_schema(openapi_schema: dict) -> dict:
    """Swagger UI가 파일 업로드 위젯을 그릴 수 있도록 UploadFile 스키마를 보정한다."""
    schemas = openapi_schema.get("components", {}).get("schemas", {})
    for schema in schemas.values():
        properties = schema.get("properties", {})
        for property_schema in properties.values():
            if not isinstance(property_schema, dict):
                continue
            items = property_schema.get("items")
            if isinstance(items, dict):
                if items.get("type") == "string" and items.get("contentMediaType") == "application/octet-stream":
                    items.pop("contentMediaType", None)
                    items["format"] = "binary"
                continue
            if property_schema.get("type") == "string" and property_schema.get("contentMediaType") == "application/octet-stream":
                property_schema.pop("contentMediaType", None)
                property_schema["format"] = "binary"
    return openapi_schema


def create_app() -> FastAPI:
    """애플리케이션 인스턴스를 생성한다."""
    log_path = configure_logging()
    logger.info("create_app started output_log=%s", log_path)
    initialize_database()
    app = FastAPI(title="doc2spec", version="0.1.0")
    app.include_router(cases_router)
    app.include_router(extractions_router)
    app.include_router(model_runtime_router)
    app.include_router(rules_router)

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):
        start = time.perf_counter()
        logger.info("http request started method=%s path=%s", request.method, request.url.path)
        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.exception(
                "http request failed method=%s path=%s elapsed_ms=%.2f",
                request.method,
                request.url.path,
                elapsed_ms,
            )
            raise
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "http request completed method=%s path=%s status=%s elapsed_ms=%.2f",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    def custom_openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        openapi_schema = get_openapi(
            title=app.title,
            version=app.version,
            routes=app.routes,
            description=app.description,
        )
        app.openapi_schema = _patch_file_upload_schema(openapi_schema)
        return app.openapi_schema

    app.openapi = custom_openapi
    logger.info("create_app completed routes=%s", len(app.routes))
    return app
