# CODEX

## 2026-04-09 00:00
- `/home/a524405/doc2spec`를 작업 기본 경로로 확정했다.
- `INSTRUCTION.md`, `AGENT.md`, `CODING_RULES.md`, `NAMING_RULES.md`, `DOCUMENTATION_RULES.md`를 검토했다.
- `version2`를 기준으로 초기 저장소 구조와 FastAPI 기반 서비스 골격을 생성했다.
- 루트 문서, 품질 설정, 기본 테스트를 추가했다.
- `.venv`를 생성하고 프로젝트 의존성 및 문서/추론 라이브러리를 설치했다.
- `/home/a524405/models` 아래에 `docling`, `glm-ocr`, `qwen3-8b` 모델을 다운로드했다.
- root 기준 `nvidia-smi`로 A100 40GB 4장 인식을 확인했다.
- `nvidia-fabricmanager`는 `NV_WARN_NOTHING_TO_DO`로 실패 중이지만, 기본 GPU 접근 자체는 가능함을 확인했다.
- `DoclingParser`, `GlmOcrClient`, `Qwen3Client`를 추가해 로컬 모델 경로를 실제 런타임 어댑터에 연결했다.
- `validate_runtime_dependencies()`와 관련 단위 테스트를 추가하고 전체 테스트 8건 통과를 확인했다.
- `prompt.txt`와 `sample_data/*.pdf`를 읽는 `ExtractionRuntime`을 추가했다.
- 샘플 문서 기준 파싱 결과와 분류 기반 추출 흐름을 검증했다.
- 단위/통합 테스트를 포함해 전체 테스트 12건 통과를 확인했다.
- `DocumentBundleParser`, `PdfPageRenderer`, `DbDrivenExtractionEngine`를 추가해 `Docling` 실패 시 `GLM-OCR` fallback과 `Qwen3` DB 주입형 추출 경로를 연결했다.
- 호스트 GPU에서 `GLM-OCR` 실제 OCR과 `Qwen3` 하이브리드 추출 실행을 확인했다.
- `.venv`의 PyTorch를 `2.10.0+cu128` / `0.25.0+cu128` 조합으로 교체했고, 호스트 권한 Python에서 CUDA 12.8과 A100 4장 인식을 확인했다.
- `version3` 요구사항에 맞춰 Postgres 기반 코드 마스터, 조직, 분류 스키마/값, 필드 정의, 필드 규칙, 케이스, 결과 저장 테이블을 추가했다.
- API 입력의 `company / department / team`으로 규칙 번들을 조회하고, 분류 결과에 맞는 필드 규칙만 Qwen3에 주입하는 경로로 전환했다.
- 원격 Postgres에 실제 테이블을 생성하고 시드 데이터를 적재했다. 현재 적재 건수는 `code_master 35`, `org_unit 16`, `classification_schema 4`, `classification_value 7`, `field_definition 8`, `field_rule 8`이다.
