import base64
import json
from pathlib import Path
from urllib import request

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption

from doc2spec.infra.document.structured_json import LosslessJsonFormatter
from doc2spec.infra.document.structured_markdown import StructuredMarkdownFormatter


class DoclingParser:
    """오프라인 Docling 변환기 래퍼."""

    def __init__(self, artifacts_path: str, server_url: str | None = None) -> None:
        self._artifacts_path = Path(artifacts_path)
        self._server_url = server_url.rstrip("/") if server_url else None
        self._converter: DocumentConverter | None = None
        self._json_formatter = LosslessJsonFormatter()
        self._markdown_formatter = StructuredMarkdownFormatter()

    @property
    def artifacts_path(self) -> Path:
        """Docling 아티팩트 경로를 반환한다."""
        return self._artifacts_path

    @property
    def server_url(self) -> str | None:
        """원격 Docling 서버 URL을 반환한다."""
        return self._server_url

    def validate(self) -> None:
        """오프라인 아티팩트 경로가 유효한지 확인한다."""
        if self._server_url:
            return
        if not self._artifacts_path.exists():
            raise FileNotFoundError(f"Docling 아티팩트 경로를 찾을 수 없다: {self._artifacts_path}")
        if not self._artifacts_path.is_dir():
            raise NotADirectoryError(
                f"Docling 아티팩트 경로가 디렉터리가 아니다: {self._artifacts_path}"
            )

    def get_converter(self) -> DocumentConverter:
        """오프라인 아티팩트를 사용하는 변환기를 지연 생성한다."""
        if self._converter is None:
            self.validate()
            pipeline_options = PdfPipelineOptions(
                artifacts_path=self._artifacts_path,
                enable_remote_services=False,
                do_ocr=False,
                force_backend_text=True,
            )
            self._converter = DocumentConverter(
                allowed_formats=[InputFormat.PDF],
                format_options={
                    InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
                },
            )
        return self._converter

    def convert(self, file_path: str):
        """PDF를 Docling 문서 객체로 변환한다."""
        path = Path(file_path)
        return self.get_converter().convert(path)

    def convert_to_markdown(self, file_path: str) -> str:
        """PDF를 구조화된 Markdown으로 변환한다."""
        path = Path(file_path)
        if self._server_url:
            body = json.dumps(
                {
                    "file_name": path.name,
                    "file_base64": base64.b64encode(path.read_bytes()).decode("utf-8"),
                }
            ).encode("utf-8")
            http_request = request.Request(
                f"{self._server_url}/v1/convert/markdown",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(http_request, timeout=300) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return str(payload["markdown"])

        conversion_result = self.convert(str(path))
        try:
            markdown = self._markdown_formatter.format_docling_document(conversion_result.document)
        except Exception:
            markdown = ""
        if markdown:
            return markdown
        return conversion_result.document.export_to_markdown()

    def convert_to_lossless_json(self, file_path: str) -> dict[str, object]:
        """PDF를 lossless JSON 구조로 변환한다."""
        path = Path(file_path)
        if self._server_url:
            try:
                body = json.dumps(
                    {
                        "file_name": path.name,
                        "file_base64": base64.b64encode(path.read_bytes()).decode("utf-8"),
                    }
                ).encode("utf-8")
                http_request = request.Request(
                    f"{self._server_url}/v1/convert/lossless-json",
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with request.urlopen(http_request, timeout=300) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                return dict(payload["lossless_json"])
            except Exception:
                # 구버전 docling server 또는 일시적인 연결 오류 시 로컬 converter로 후퇴한다.
                pass

        conversion_result = self.convert(str(path))
        return self._json_formatter.format_docling_document(conversion_result.document)

    def extract_text_from_lossless_json(self, payload: dict[str, object]) -> str:
        """Lossless JSON에서 LLM 입력용 텍스트를 추출한다."""
        return self._json_formatter.extract_text_content(payload)
