import logging
from functools import lru_cache

from doc2spec.config.settings import Settings, get_settings
from doc2spec.infra.db.base import create_session_factory
from doc2spec.infra.db.bootstrap import bootstrap_database
from doc2spec.infra.db.repositories import CaseRepository, OrganizationRepository, ResultRepository, RuleRepository
from doc2spec.infra.document.docling_parser import DoclingParser
from doc2spec.infra.document.pdf_renderer import PdfPageRenderer
from doc2spec.infra.llm.client import GlmOcrClient, Qwen3Client
from doc2spec.infra.queue.scheduler import InMemoryCaseScheduler
from doc2spec.workflows.extraction.db_driven_extractor import DbDrivenExtractionEngine
from doc2spec.workflows.extraction.db_prompt_builder import DbPromptBuilder
from doc2spec.workflows.extraction.document_bundle_parser import DocumentBundleParser
from doc2spec.workflows.extraction.execution_service import ExtractionExecutionService
from doc2spec.workflows.extraction.prompt_loader import PromptLoader
from doc2spec.workflows.extraction.runtime import ExtractionRuntime
from doc2spec.workflows.extraction.service import ExtractionOrchestrator
from doc2spec.workflows.intake.service import CaseSubmissionService
from doc2spec.workflows.model_runtime.service import ModelRuntimeService
from doc2spec.workflows.rules.import_service import RuleImportService

logger = logging.getLogger(__name__)


@lru_cache
def get_docling_parser() -> DoclingParser:
    """Docling 오프라인 파서를 반환한다."""
    settings = get_settings()
    parser = DoclingParser(
        artifacts_path=settings.docling_artifacts_path,
        server_url=settings.docling_server_url,
    )
    parser.validate()
    logger.info(
        "docling parser initialized server_url=%s artifacts_path=%s",
        settings.docling_server_url,
        settings.docling_artifacts_path,
    )
    return parser


@lru_cache
def get_session_factory():
    """DB 세션 팩토리를 반환한다."""
    settings = get_settings()
    return create_session_factory(settings.database_url)


@lru_cache
def initialize_database() -> bool:
    """DB 스키마와 시드 데이터를 초기화한다."""
    logger.info("database initialization started")
    bootstrap_database(get_session_factory())
    logger.info("database initialization completed")
    return True


def reset_dependency_caches() -> None:
    """테스트와 재초기화를 위한 캐시 초기화."""
    for fn in [
        get_settings,
        get_docling_parser,
        get_session_factory,
        initialize_database,
        get_glm_ocr_client,
        get_qwen3_client,
        get_qwen3_8b_benchmark_client,
        get_qwen3_32b_benchmark_client,
        get_runtime_settings,
        get_prompt_loader,
        get_pdf_page_renderer,
        get_document_bundle_parser,
        get_db_prompt_builder,
        get_db_driven_extraction_engine,
        get_extraction_runtime,
    ]:
        if hasattr(fn, "cache_clear"):
            fn.cache_clear()


@lru_cache
def get_glm_ocr_client() -> GlmOcrClient:
    """GLM-OCR 로컬 어댑터를 반환한다."""
    settings = get_settings()
    client = GlmOcrClient(
        model_path=settings.glm_ocr_model_path,
        device_map=settings.glm_ocr_device_map,
        torch_dtype=settings.model_torch_dtype,
        server_url=settings.glm_ocr_server_url,
    )
    client.validate()
    logger.info(
        "glm_ocr client initialized server_url=%s model_path=%s",
        settings.glm_ocr_server_url,
        settings.glm_ocr_model_path,
    )
    return client


@lru_cache
def get_qwen3_client() -> Qwen3Client:
    """Qwen3 로컬 어댑터를 반환한다."""
    settings = get_settings()
    client = Qwen3Client(
        model_path=settings.qwen3_model_path,
        device_map=settings.qwen3_device_map,
        torch_dtype=settings.model_torch_dtype,
        server_url=settings.qwen3_server_url,
    )
    client.validate()
    logger.info(
        "qwen3 runtime client initialized server_url=%s model_path=%s",
        settings.qwen3_server_url,
        settings.qwen3_model_path,
    )
    return client


@lru_cache
def get_qwen3_8b_benchmark_client() -> Qwen3Client:
    """Qwen3 8B 성능 측정용 클라이언트를 반환한다."""
    settings = get_settings()
    client = Qwen3Client(
        model_path=settings.qwen3_model_path,
        device_map=settings.qwen3_device_map,
        torch_dtype=settings.model_torch_dtype,
        server_url=settings.qwen3_8b_server_url,
    )
    client.validate()
    logger.info(
        "qwen3 8b benchmark client initialized server_url=%s model_path=%s",
        settings.qwen3_8b_server_url,
        settings.qwen3_model_path,
    )
    return client


@lru_cache
def get_qwen3_32b_benchmark_client() -> Qwen3Client:
    """Qwen3 32B 성능 측정용 클라이언트를 반환한다."""
    settings = get_settings()
    client = Qwen3Client(
        model_path=settings.qwen3_32b_model_path,
        device_map=settings.qwen3_device_map,
        torch_dtype=settings.model_torch_dtype,
        server_url=settings.qwen3_32b_server_url,
    )
    client.validate()
    logger.info(
        "qwen3 32b benchmark client initialized server_url=%s model_path=%s",
        settings.qwen3_32b_server_url,
        settings.qwen3_32b_model_path,
    )
    return client


@lru_cache
def get_runtime_settings() -> Settings:
    """런타임 설정을 반환한다."""
    return get_settings()


@lru_cache
def get_prompt_loader() -> PromptLoader:
    """공통 응답 포맷 프롬프트 로더를 반환한다."""
    settings = get_settings()
    return PromptLoader(prompt_path=settings.format_prompt_path)


@lru_cache
def get_pdf_page_renderer() -> PdfPageRenderer:
    """PDF 페이지 렌더러를 반환한다."""
    return PdfPageRenderer()


@lru_cache
def get_document_bundle_parser() -> DocumentBundleParser:
    """문서 번들 파서를 반환한다."""
    settings = get_settings()
    return DocumentBundleParser(
        parser=get_docling_parser(),
        page_renderer=get_pdf_page_renderer(),
        glm_ocr_client=get_glm_ocr_client(),
        enable_glm_ocr_fallback=settings.enable_glm_ocr_fallback,
        document_text_min_length=settings.document_text_min_length,
    )


@lru_cache
def get_db_prompt_builder() -> DbPromptBuilder:
    """DB 프롬프트 조립기를 반환한다."""
    return DbPromptBuilder()


@lru_cache
def get_db_driven_extraction_engine() -> DbDrivenExtractionEngine:
    """DB 기반 추출 엔진을 반환한다."""
    settings = get_settings()
    return DbDrivenExtractionEngine(
        qwen_client=get_qwen3_client(),
        prompt_builder=get_db_prompt_builder(),
        max_parallel_calls=settings.qwen3_max_parallel_calls,
        max_input_tokens=settings.qwen3_max_input_tokens,
        max_new_tokens=settings.qwen3_max_new_tokens,
    )


@lru_cache
def get_extraction_runtime() -> ExtractionRuntime:
    """문서 추출 런타임을 반환한다."""
    return ExtractionRuntime(
        document_parser=get_document_bundle_parser(),
        prompt_loader=get_prompt_loader(),
        extraction_engine=get_db_driven_extraction_engine(),
    )


def get_case_submission_service() -> CaseSubmissionService:
    """케이스 접수 서비스를 생성한다."""
    initialize_database()
    scheduler = InMemoryCaseScheduler()
    orchestrator = ExtractionOrchestrator(scheduler=scheduler)
    session = get_session_factory()()
    return CaseSubmissionService(
        organization_repository=OrganizationRepository(session),
        rule_repository=RuleRepository(session),
        case_repository=CaseRepository(session),
        orchestrator=orchestrator,
    )


def get_extraction_execution_service() -> ExtractionExecutionService:
    """동기 추출 실행 서비스를 생성한다."""
    initialize_database()
    session = get_session_factory()()
    return ExtractionExecutionService(
        organization_repository=OrganizationRepository(session),
        rule_repository=RuleRepository(session),
        case_repository=CaseRepository(session),
        result_repository=ResultRepository(session),
        extraction_runtime=get_extraction_runtime(),
    )


def get_rule_import_service() -> RuleImportService:
    """엑셀 규칙 업로드 서비스를 생성한다."""
    initialize_database()
    session = get_session_factory()()
    return RuleImportService(
        organization_repository=OrganizationRepository(session),
        rule_repository=RuleRepository(session),
    )


def get_model_runtime_service() -> ModelRuntimeService:
    """모델 기능 단위 벤치마크 서비스를 생성한다."""
    return ModelRuntimeService(
        docling_parser=get_docling_parser(),
        page_renderer=get_pdf_page_renderer(),
        glm_ocr_client=get_glm_ocr_client(),
        qwen3_8b_client=get_qwen3_8b_benchmark_client(),
        qwen3_32b_client=get_qwen3_32b_benchmark_client(),
    )


def validate_runtime_dependencies() -> None:
    """기본 런타임 의존성 경로를 사전 검증한다."""
    initialize_database()
    get_docling_parser()
    get_glm_ocr_client()
    get_qwen3_client()
    get_prompt_loader().load()
