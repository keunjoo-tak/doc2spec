# doc2spec

`doc2spec`은 설계 문서 묶음을 입력받아, 조직별로 축적된 추출 규칙과 암묵지를 Postgres에서 조회한 뒤, 로컬 LLM으로 구조화된 설계값 JSON을 반환하는 온프레미스 문서 이해 서비스다. 현재 구현은 `Docling lossless JSON + GLM-OCR fallback + Qwen3 + PostgreSQL` 조합을 기준으로 동작한다.

## 1. 프로젝트 개요

### 목표
- 문서마다 달라지는 표현을 코드에 하드코딩하지 않고, `회사 / 부서 / 팀 / 설계 대상 유형` 기준의 추출 규칙을 DB에서 읽어 적용한다.
- 설계 문서 원문, 팀별 키워드/암묵지, 분류 체계, 구조화된 프롬프트 템플릿을 함께 LLM에 공급해 제품별 설계값을 구조화한다.
- 온프레미스 환경에서 오프라인 모델 경로만으로 실행 가능하도록 구성한다.
- 현업이 전달한 프롬프트 원문을 그대로 코드에 묶지 않고, 엑셀 기반 입력 포맷으로 구조화해 DB로 적재할 수 있게 한다.

### 핵심 설계 원칙
- 룰 소스는 코드가 아니라 DB다.
- 입력 문서 파싱과 추출 규칙 해석을 분리한다.
- 분류와 필드 추출을 2단계로 나눠, 설계 대상 유형이 확정된 뒤 해당 필드 규칙만 선택한다.
- 프롬프트 그룹은 팀별 선택 힌트일 뿐 공통 규칙이 아니며, 실제 상세 추출 배치는 토큰 예산 기준으로 동적으로 분할한다.
- 현업 입력은 `팀프롬프트 + 분류스키마 + 키워드정의` 형태로 정규화한다.
- 결과는 API 응답과 DB 적재를 동시에 지원한다.

### 현재 구현 범위
- FastAPI 기반 업로드 API
- 조직 정보 기반 규칙 번들 조회
- `Docling` 중심 문서 파싱
- `Docling` 출력의 lossless JSON 정규화
- 저텍스트 PDF 또는 파싱 실패 시 `GLM-OCR` fallback
- DB `prompt_template` + `field_rule` + `field_prompt_metadata` 기반 `Qwen3` 추출
- 현업 규칙 엑셀 업로드 API
- 추출 결과의 `project_extraction_result` 저장

### 현재 샘플 기준 적용 조직
- 회사: `HD현대일렉트릭`
- 부서: `전력기기 고압차단기설계`
- 팀: `고압차단기설계팀`
- 샘플 자산:
  - `sample_data/고차/fupsheet_prompt.json`
  - `sample_data/고차/fupsheet_prompt_260525.txt`
  - `sample_data/고차/hcb_keyword_input_template.xlsx`
  - `sample_data/고차/PromptManager.py`, `sample_data/고차/fupsheet_service.py`

### 추가 샘플 기준 적용 조직
- 회사: `HD현대일렉트릭`
- 부서: `전력기기 회전기설계`
- 팀: `회전기설계1팀`
- 샘플 자산:
  - `sample_data/회전/system_prompt_1.txt`
  - `sample_data/회전/user_prompt_1.txt`
  - `sample_data/회전/system_prompt_2.txt`
  - `sample_data/회전/user_prompt_2_gen.txt`
  - `sample_data/회전/user_prompt_2_ele.txt`
  - `sample_data/회전/rotating_keyword_input_template.xlsx`

## 2. 전체 아키텍처

### 상위 흐름
1. 클라이언트가 문서 파일과 `company`, `department`, `team`을 API로 전달한다.
2. 서비스는 조직 정보를 Postgres에서 해석하고, 해당 조직의 분류 스키마, 필드 규칙, 프롬프트 템플릿을 읽는다.
3. 문서는 `Docling`으로 lossless JSON 변환을 시도한다.
4. `Docling` 결과에서 문서 구조와 본문 텍스트를 함께 추출한다.
5. 문서 파싱 실패 또는 텍스트 밀도가 낮으면 PDF를 이미지로 렌더링한 뒤 `GLM-OCR`로 본문을 복원한다.
6. DB에서 해당 팀의 `classification` 단계 프롬프트를 읽고, 문서 구조 JSON과 본문 텍스트, 조직/분류 정보를 묶어 `Qwen3`에 전달한다.
7. `Qwen3`는 `switchgear_types` JSON을 반환하고, 서비스는 이를 `classification_results`로 정규화한다.
8. 선택된 설계 대상 유형별로 DB의 팀 전용 `detail_instruction` 프롬프트와 키워드 정의를 다시 조합해 상세 추출 프롬프트를 생성한다. `detail_format`이 비어 있으면 공통 `format_prompt` fallback을 사용한다.
9. 문서 토큰 수와 팀별 프롬프트 토큰 수를 계산해 키워드 정의를 동적으로 분할하고, 최대 3개 배치까지 병렬로 `Qwen3`를 호출한다.
10. 배치 결과를 병합해 `project_extraction_result`와 API 응답 구조로 정규화한다.
11. 결과는 API 응답으로 반환되고, 동시에 Postgres 결과 테이블에 저장된다.

### 레이어 구성
- `api`: HTTP 진입점, 요청 파라미터 수집, 응답 직렬화
- `config`: 설정 로딩, 런타임 Provider, DB 초기화
- `domain`: 케이스, 규칙 번들, 추출 결과 계약
- `workflows`: intake, 문서 파싱, 프롬프트 조립, LLM 추출 orchestration, 규칙 엑셀 업로드
- `infra`: DB, 모델 로더, OCR/파서, 워크북 파서, 큐 스케줄러 등 외부 의존성 어댑터

### 주요 외부 구성요소
- PostgreSQL: 조직 정보, 분류 체계, 필드 정의, 프롬프트 템플릿, 추출 규칙, 결과 저장
- Docling: PDF/문서 lossless JSON 정규화
- GLM-OCR: 스캔 문서 OCR fallback
- Qwen3-8B: 분류 및 필드 구조화 추출
- openpyxl: 현업 키워드 엑셀 읽기/쓰기

## 3. 디렉토리 구조

```text
doc2spec/
├── README.md
├── INSTRUCTION.md
├── prompt.txt
├── format_prompt.txt
├── .env.example
├── pyproject.toml
├── scripts/
│   ├── run_all_model_servers.sh
│   ├── run_docling_server.sh
│   ├── run_glm_ocr_server.sh
│   ├── run_qwen3_8b_server.sh
│   ├── run_qwen3_32b_server.sh
│   ├── run_qwen3_32b_vllm_server.sh
│   └── stop_model_servers.sh
├── sample_data/
│   ├── 고차/
│   │   ├── 05 - Vedlegg A Arbeidsbeskrivelse (1).pdf
│   │   ├── 05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf
│   │   ├── PromptManager.py
│   │   ├── fupsheet_prompt.json
│   │   ├── fupsheet_prompt_260525.txt
│   │   ├── fupsheet_service.py
│   │   ├── hcb_keyword_input_template.xlsx
│   │   └── 고압차단기 설계부 추출로직.txt
│   └── 회전/
│       ├── HIMSEN_ispec_test.pdf
│       ├── genai_prompts.py
│       ├── ispec_worker.py
│       ├── system_prompt_1.txt
│       ├── system_prompt_2.txt
│       ├── user_prompt_1.txt
│       ├── user_prompt_2_ele.txt
│       ├── user_prompt_2_gen.txt
│       └── rotating_keyword_input_template.xlsx
├── src/doc2spec/
│   ├── api/
│   │   ├── app.py
│   │   └── routers/
│   │       ├── cases.py
│   │       ├── extractions.py
│   │       └── rules.py
│   ├── config/
│   │   ├── settings.py
│   │   └── dependencies.py
│   ├── domain/
│   │   ├── cases/models.py
│   │   ├── extraction/models.py
│   │   └── rules/models.py
│   ├── infra/
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   ├── models.py
│   │   │   ├── bootstrap.py
│   │   │   ├── repositories.py
│   │   │   └── keyword_assets.py
│   │   ├── document/
│   │   │   ├── docling_parser.py
│   │   │   ├── structured_json.py
│   │   │   └── pdf_renderer.py
│   │   ├── llm/
│   │   │   └── client.py
│   │   └── queue/
│   │       └── scheduler.py
│   └── workflows/
│       ├── intake/service.py
│       ├── extraction/
│       │   ├── service.py
│       │   ├── execution_service.py
│       │   ├── runtime.py
│       │   ├── document_bundle_parser.py
│       │   ├── db_prompt_builder.py
│       │   ├── db_driven_extractor.py
│       │   └── prompt_loader.py
│       └── rules/
│           └── import_service.py
└── tests/
    ├── unit/
    └── integration/
```

### 디렉토리별 책임
- `sample_data/`: 팀별 샘플 PDF, 현업 프롬프트 원문, 기존 참고 구현, 입력용 엑셀 템플릿
- `prompt.txt`: 과거 팀 전용 프롬프트 참고 자산. 현재 런타임 필수 입력은 아니다.
- `format_prompt.txt`: 고정 응답 스키마용 공통 fallback 프롬프트
- `infra/db/bootstrap.py`: 스키마 생성 및 초기 시드 적재
- `infra/db/repositories.py`: 조직, 규칙, 케이스, 결과 저장소
- `infra/db/keyword_assets.py`: 현업 프롬프트 JSON 파싱, 엑셀 템플릿 생성, 업로드 워크북 파싱
- `workflows/extraction/document_bundle_parser.py`: `Docling` lossless JSON 우선, `GLM-OCR` fallback 결정
- `infra/document/structured_json.py`: `Docling` 문서를 lossless JSON-safe payload로 정규화
- `workflows/extraction/db_prompt_builder.py`: DB 프롬프트와 키워드 정의를 LLM 입력 프롬프트로 재조립
- `workflows/extraction/db_driven_extractor.py`: Qwen3 기반 분류/그룹별 상세 추출 실행
- `workflows/rules/import_service.py`: 업로드된 엑셀을 검증해 DB에 반영

## 4. 서비스 상세

### 4.1 입력과 출력

#### 케이스 접수 API 입력
- `Content-Type`: `multipart/form-data`
- 필수 form field
  - `company`: 회사명
  - `department`: 부서명
  - `team`: 팀명
  - `files`: 업로드 파일 1건 이상

#### 케이스 접수 API 출력
- `case_id`
- `status`
- `policy_version`
- `model_version`
- `accepted_tasks`

#### 동기 추출 API 입력
- `Content-Type`: `multipart/form-data`
- 필수 form field
  - `company`
  - `department`
  - `team`
  - `files`

#### 동기 추출 API 출력
- `case_id`
- `company_code`
- `dept_code`
- `team_code`
- `classification_results`
- `extracted_fields`
- `extraction_method`

#### 문서 파싱 내부 표준 구조
- `Docling` 성공 시
  - `ParsedDocument.lossless_json`: `doc2spec.docling.lossless.v1`
  - `ParsedDocument.text_content`: LLM 입력용 본문 텍스트
  - `ParsedDocument.parse_method`: `docling_json`
- `GLM-OCR` fallback 시
  - `ParsedDocument.lossless_json`: `doc2spec.ocr.lossless.v1`
  - `ParsedDocument.text_content`: OCR 정규화 본문 텍스트
  - `ParsedDocument.markdown`: 페이지 마커가 포함된 Markdown
  - `ParsedDocument.parse_method`: `glm_ocr`

#### `Docling` lossless JSON 예시
```json
{
  "schema_name": "doc2spec.docling.lossless.v1",
  "source_file": "HIMSEN_ispec_test.pdf",
  "pages": [
    {
      "page_number": 1,
      "items": [
        {
          "item_type": "heading",
          "text": "GENERAL REQUIREMENTS",
          "level": 2,
          "bbox": [72.0, 96.0, 514.0, 122.0]
        },
        {
          "item_type": "paragraph",
          "text": "The generator shall operate at 60 Hz and 690 V.",
          "bbox": [72.0, 130.0, 520.0, 168.0]
        },
        {
          "item_type": "table",
          "caption": "Main Rated Data",
          "columns": ["Item", "Value"],
          "rows": [
            ["Frequency", "60 Hz"],
            ["Rated Voltage", "690 V"]
          ]
        }
      ]
    }
  ],
  "text_content": "GENERAL REQUIREMENTS The generator shall operate at 60 Hz and 690 V. Main Rated Data Frequency 60 Hz Rated Voltage 690 V"
}
```

위 예시는 설명용 축약본이다. 실제 payload는 페이지 수, bbox, 표/리스트/캡션 구조, 추가 메타데이터가 더 포함될 수 있다.

#### 규칙 엑셀 업로드 API 입력
- `Content-Type`: `multipart/form-data`
- 필수 form field
  - `company`
  - `department`
  - `team`
  - `workbook`: 현업이 작성한 `.xlsx`
- 선택 form field
  - `replace_existing`: 기존 조직 프롬프트/필드 자산을 비활성화 후 재적재할지 여부

#### 규칙 엑셀 업로드 API 출력
- `company_code`
- `dept_code`
- `team_code`
- `classification_code`
- `imported_prompt_templates`
- `imported_fields`
- `replace_existing`
- `policy_version`

### 4.2 처리 흐름

#### `POST /api/v1/cases`
1. 조직명으로 `org_unit`을 조회한다.
2. 조직에 매핑된 분류 체계, 프롬프트 템플릿, 필드 규칙을 `RuleBundle`로 조합한다.
3. `extraction_case`, `case_document`에 접수 정보를 저장한다.
4. 인메모리 스케줄러에 `normalization`, `extraction` 작업을 예약한다.
5. `202 Accepted`로 케이스 접수 결과를 반환한다.

#### `POST /api/v1/extractions/run`
1. 조직명으로 `org_unit`을 조회한다.
2. 분류 스키마, 프롬프트 템플릿, 필드 규칙을 DB에서 읽어 `RuleBundle`을 생성한다.
3. 케이스를 `processing` 상태로 생성한다.
4. 업로드 파일을 임시 디렉토리에 저장한다.
5. `Docling`으로 문서를 lossless JSON으로 파싱한다.
6. lossless JSON에서 `text_content`를 추출해 LLM 입력용 문서 본문을 만든다.
7. 파싱 실패 또는 본문 길이가 기준 이하이면 `GLM-OCR`로 재시도한다.
8. DB에서 해당 팀의 `classification` 단계 프롬프트와 문서 구조 JSON + 본문 + 조직/분류 정보를 합쳐 Qwen3 분류 프롬프트를 생성한다.
9. 분류 결과의 `switchgear_types`를 내부 `classification_results` 구조로 정규화한다.
10. 설계 대상 유형별로 팀 전용 `detail_instruction` 프롬프트 + 키워드 정의를 합쳐 상세 추출 프롬프트를 생성하고, `detail_format`이 없으면 공통 `format_prompt` fallback을 사용한다.
11. 문서 토큰 수와 프롬프트 토큰 수를 계산해 키워드 정의를 배치로 분할한다.
12. 최대 3개 배치까지 병렬로 Qwen3를 호출하고 결과를 병합한다.
13. `project_extraction_result`에 반영한다.
14. 케이스 상태를 `completed`로 갱신하고 응답을 반환한다.

#### `POST /api/v1/rules/import`
1. 조직명으로 `org_unit`을 조회한다.
2. 업로드된 `.xlsx`를 메모리에서 읽고 시트 구조를 검증한다.
3. `팀프롬프트` 시트에서 `prompt_template` 적재 대상 데이터를 읽는다. 하위 호환을 위해 `공통프롬프트`도 읽을 수 있다.
4. `분류스키마` 시트에서 조직 기준 분류 정의를 읽는다.
5. `키워드정의` 시트에서 필드 정의, 추출 로직, 암묵지, 프롬프트 그룹 정보를 읽는다.
6. `replace_existing=true`이면 기존 활성 자산을 비활성화한 뒤 새 버전으로 적재한다.
7. `prompt_template`, `classification_schema`, `field_definition`, `field_rule`, `field_prompt_metadata`를 upsert한다.
8. 반영 건수와 최신 정책 버전을 응답으로 반환한다.

### 4.3 DB 기반 규칙 해석 방식

#### 규칙 조합 기준
- 조직: `org_unit`
- 분류 스키마: `classification_schema`
- 분류값: `classification_value`
- 필드 정의: `field_definition`
- 필드별 추출 로직: `field_rule`
- 필드별 프롬프트 메타: `field_prompt_metadata`
- 조직별 프롬프트 템플릿: `prompt_template`

#### LLM에 공급되는 규칙 정보
- 팀 전용 `system`, `classification`, `detail_instruction` 단계 프롬프트
- 공통 fallback 또는 팀 전용 `detail_format` 프롬프트
- 필드 코드와 이름
- 시리얼 번호와 카테고리명
- 정의와 설명
- 출력 포맷과 단위
- 동의어
- 우선 참조 문서 순서
- 예외 규칙
- 암묵지
- 프롬프트 그룹
- 분류값 조건

#### 현업 프롬프트 구조화 전략
- 현업이 전달한 장문 프롬프트 원문은 직접 런타임에 투입하지 않는다.
- 먼저 JSON 또는 텍스트 원문을 `prompt_template`와 `키워드정의` 행 단위로 분해한다.
- 그룹형 프롬프트는 팀에 따라 `A_H`, `I_U` 같은 `prompt_group`으로 저장할 수 있으나, 이는 공통 전제 조건이 아니다.
- 런타임에는 `prompt_group`을 힌트로만 참고하고, 실제 배치 분할은 문서/프롬프트 토큰 수를 기준으로 동적으로 계산한다.
- 이 방식으로 조직별 수백 개 키워드를 코드 수정 없이 DB 데이터로 운영할 수 있다.

#### 핵심 테이블 관계 요약

| 테이블 | 역할 | 주요 관계 |
| --- | --- | --- |
| `org_unit` | 회사/부서/팀 식별자와 표시명 관리 | `classification_schema`, `field_definition`, `prompt_template`의 부모 |
| `classification_schema` | 조직별 분류 축 정의 | `org_unit` N:1, `classification_value` 1:N, `field_rule` 1:N |
| `classification_value` | 분류 후보값 정의 | `classification_schema` N:1, `field_rule` 1:N |
| `field_definition` | 추출 대상 키워드의 정적 정의 | `org_unit` N:1, `field_rule` 1:N, `field_prompt_metadata` 1:1 |
| `field_rule` | 분류 조건별 추출 로직과 암묵지 | `field_definition` N:1, `classification_schema` N:1, `classification_value` N:1 nullable |
| `field_prompt_metadata` | 시리얼 번호, 카테고리, 프롬프트 그룹 등 런타임 조립용 메타 | `field_definition` 1:1 |
| `prompt_template` | 조직별 팀 전용 프롬프트 템플릿 | `org_unit` N:1 |
| `extraction_case` | 요청 단위 실행 메타데이터 | `case_document` 1:N |
| `case_document` | 케이스에 포함된 원본 파일 메타 | `extraction_case` N:1 |
| `project_extraction_result` | 최종 추출 결과 저장 | 케이스/조직/제품 키 기준 조회 대상 |

#### 런타임 조회 순서
1. `org_unit`에서 `company / department / team` 문자열을 코드 체계로 해석한다.
2. `prompt_template`에서 조직별 `system`, `classification`, `detail_instruction`, `detail_format` 프롬프트를 읽는다.
3. `classification_schema`와 `classification_value`에서 설계 대상 유형 후보를 읽는다.
4. `field_definition + field_rule + field_prompt_metadata`를 조합해 팀별 키워드 정의를 만든다.
5. 문서 토큰 수와 프롬프트 토큰 수를 계산해 상세 추출 배치를 동적으로 나눈다.
6. 추출 완료 후 `extraction_case`, `case_document`, `project_extraction_result`에 실행 결과를 저장한다.

#### ERD 다이어그램용 Mermaid 초안
```mermaid
erDiagram
    ORG_UNIT ||--o{ CLASSIFICATION_SCHEMA : has
    ORG_UNIT ||--o{ FIELD_DEFINITION : owns
    ORG_UNIT ||--o{ PROMPT_TEMPLATE : owns

    CLASSIFICATION_SCHEMA ||--o{ CLASSIFICATION_VALUE : has
    CLASSIFICATION_SCHEMA ||--o{ FIELD_RULE : scopes

    CLASSIFICATION_VALUE ||--o{ FIELD_RULE : narrows

    FIELD_DEFINITION ||--o{ FIELD_RULE : drives
    FIELD_DEFINITION ||--|| FIELD_PROMPT_METADATA : annotates

    EXTRACTION_CASE ||--o{ CASE_DOCUMENT : includes

    ORG_UNIT {
        int id PK
        string company_code
        string dept_code
        string team_code
    }
    CLASSIFICATION_SCHEMA {
        int classification_schema_id PK
        int org_unit_id FK
        string classification_code
        string classification_name
    }
    CLASSIFICATION_VALUE {
        int classification_value_id PK
        int classification_schema_id FK
        string value_code
        string value_name
    }
    FIELD_DEFINITION {
        int field_id PK
        int org_unit_id FK
        string field_code
        string field_name
    }
    FIELD_RULE {
        int field_rule_id PK
        int field_id FK
        int classification_schema_id FK
        int classification_value_id FK
    }
    FIELD_PROMPT_METADATA {
        int field_id PK_FK
        string serial_number
        string prompt_group
    }
    PROMPT_TEMPLATE {
        int id PK
        int org_unit_id FK
        string subject
        string stage
    }
    EXTRACTION_CASE {
        string case_id PK
        string company_code
        string dept_code
        string team_code
    }
    CASE_DOCUMENT {
        int id PK
        string case_id FK
        string file_name
    }
    PROJECT_EXTRACTION_RESULT {
        int id PK
        string project_id
        string field_code
        string classification_value_code
    }
```

#### ERD 해석 포인트
- 조직 단위(`org_unit`)를 기준으로 분류 체계, 필드 정의, 프롬프트 템플릿이 나뉜다.
- `field_definition`은 정적 키워드 사전이고, `field_rule`은 분류 조건별 추출 로직이다.
- `field_prompt_metadata`는 LLM 프롬프트 조립을 위한 보조 메타다.
- `project_extraction_result`는 현재 ORM상 직접 외래키를 두지 않고, 실행 시점 코드값과 프로젝트 키를 저장하는 결과 테이블이다.

### 4.4 응답 예시

#### 케이스 접수 응답 예시
```json
{
  "case_id": "7d72acb0-1ce7-45f0-a0f2-01c8b2dd8fd1",
  "status": "pending",
  "policy_version": "2025-02-01T10:20:00+00:00",
  "model_version": "qwen3",
  "accepted_tasks": [
    {
      "queue_name": "normalization",
      "task_name": "normalize_documents"
    },
    {
      "queue_name": "extraction",
      "task_name": "extract_fields"
    }
  ]
}
```

#### 동기 추출 응답 예시
```json
{
  "case_id": "f2d46f74-2e8f-4a88-9a69-69cc2eb4e07c",
  "company_code": "HDE",
  "dept_code": "C",
  "team_code": "C01",
  "classification_results": [
    {
      "classification_code": "SWITCHGEAR_TYPE",
      "classification_name": "설계 대상 유형",
      "selected_values": [
        {
          "value_code": "HV_GIS_145KV",
          "value_name": "145kV GIS",
          "product_key": "HV_GIS_145KV",
          "evidence_text": "145 kV gas-insulated switchgear ..."
        }
      ]
    }
  ],
  "extracted_fields": [
    {
      "item_id": "RSTWC",
      "category": "SWITCHGEAR_TYPE",
      "spec_item": "Rated Short-Time Withstand Current",
      "value": "40",
      "normalized_value": "40",
      "reference": "Rated short-time withstand current: 40 kA",
      "field_code": "RSTWC",
      "classification_code": "SWITCHGEAR_TYPE",
      "classification_value_code": "HV_GIS_145KV",
      "product_key": "HV_GIS_145KV",
      "source_document_type": "pdf",
      "confidence_score": 0.85,
      "review_status": "pending",
      "evidence": [
        {
          "source_file": "05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf",
          "excerpt": "Rated short-time withstand current: 40 kA"
        }
      ]
    }
  ],
  "extraction_method": "db_qwen3"
}
```

#### 규칙 엑셀 업로드 응답 예시
```json
{
  "company_code": "HDE",
  "dept_code": "C",
  "team_code": "C01",
  "classification_code": "SWITCHGEAR_TYPE",
  "imported_prompt_templates": 6,
  "imported_fields": 243,
  "replace_existing": false,
  "policy_version": "2026-04-13T03:10:22+00:00"
}
```

### 4.5 에러 처리 정책

#### 현재 구현 기준
- FastAPI form validation 실패: `422 Unprocessable Entity`
- 존재하지 않는 조직명 입력: 현재 `ValueError`가 발생하며 별도 HTTP 매핑이 없어 `500 Internal Server Error`로 처리된다.
- 모델 경로 누락 또는 잘못된 경로: 의존성 초기화 시 예외 발생
- 문서 파싱 실패 + OCR fallback 비활성화: 런타임 예외 발생
- Qwen3 응답에서 JSON 파싱 실패: 런타임 예외 발생
- 엑셀 시트 누락 또는 빈 시트: `ValueError` 발생
- 엑셀 컬럼명 불일치 또는 셀 값 형식 오류: 워크북 파싱 단계에서 예외 발생
- DB 저장 실패: SQLAlchemy 예외 발생

#### 운영상 주의사항
- 동기 추출 중 예외가 발생하면 현재 구현상 `failed` 상태 갱신 전 종료될 수 있다.
- 조직/규칙 미존재, 모델 로딩 실패, LLM JSON 파싱 실패, 엑셀 파싱 실패에 대한 명시적 예외 매핑은 후속 보강 대상이다.
- `replace_existing=true`는 기존 자산을 삭제하지 않고 비활성화 후 신규 버전을 적재하는 방식이다.

## 5. 엔드포인트

### `GET /health`
- 목적: 프로세스 생존 확인
- 응답 예시

```json
{
  "status": "ok"
}
```

### `POST /api/v1/cases`
- 목적: 문서 묶음 추출 케이스 접수
- 요청 형식: `multipart/form-data`
- 상태 코드: `202 Accepted`
- 주요 응답 필드
  - `case_id`
  - `status`
  - `policy_version`
  - `model_version`
  - `accepted_tasks`

### `POST /api/v1/extractions/run`
- 목적: 규칙 조회부터 추출, 결과 저장까지 동기 실행
- 요청 형식: `multipart/form-data`
- 상태 코드: `200 OK`
- 주요 응답 필드
  - `case_id`
  - `company_code`
  - `dept_code`
  - `team_code`
  - `classification_results`
  - `extracted_fields`
  - `extraction_method`

### `POST /api/v1/rules/import`
- 목적: 현업 작성 규칙 엑셀을 DB에 반영
- 요청 형식: `multipart/form-data`
- 상태 코드: `200 OK`
- 주요 응답 필드
  - `company_code`
  - `dept_code`
  - `team_code`
  - `classification_code`
  - `imported_prompt_templates`
  - `imported_fields`
  - `replace_existing`
  - `policy_version`

## 6. 유틸 및 공통 모듈

### Provider
- `src/doc2spec/config/dependencies.py`
- `lru_cache` 기반 Provider 함수로 설정, DB 세션 팩토리, 모델 클라이언트, 파서, 런타임 서비스를 조립한다.
- 앱 시작 시 `initialize_database()`를 호출해 테이블 생성과 시드 적재를 보장한다.
- 규칙 업로드 서비스와 추출 런타임이 동일한 Repository 계층을 공유한다.

### Logging
- 현재 별도 구조화 로깅 모듈은 없다.
- `app.py` 실행 시 루트 경로의 `output.log`가 생성된다.
- HTTP 요청, 조직 조회, 규칙 로드, 문서 파싱, 분류, 배치 추출, 결과 저장, 모델 기능 단위 실행 로그가 `logging.info`로 기록된다.

### 동시성 제어
- API 엔드포인트는 `async` 함수로 노출된다.
- 케이스 접수 시 `InMemoryCaseScheduler`가 작업 예약 정보만 보관한다.
- 실제 분산 큐, 워커 풀, 세마포어 기반 GPU 동시성 제어는 아직 적용되지 않았다.
- 현재 `POST /api/v1/extractions/run`은 프로세스 내부에서 동기적으로 추출을 끝까지 수행한다.
- 상세 추출은 토큰 예산 기반 배치 단위로 병렬 호출된다.
- LLM 동시 호출 수는 최대 `3`으로 제한된다.

### 외부 연동
- DB: SQLAlchemy + `psycopg`
- 문서 파서: `Docling`
- 문서 내부 표준: `lossless_json + text_content`
- OCR: `GLM-OCR`
- LLM: `Qwen3`
- PDF 이미지 변환: `PdfPageRenderer`
- 워크북 입출력: `openpyxl`

### 모델 서버
- `src/doc2spec/model_servers/docling_server.py`: Docling lossless JSON/Markdown 변환 서버
- `src/doc2spec/model_servers/glm_ocr_server.py`: GLM-OCR OCR 서버
- `src/doc2spec/model_servers/qwen_server.py`: Qwen3 텍스트/JSON/토큰 계산 서버
- `src/doc2spec/model_servers/qwen_vllm_server.py`: Qwen3 32B vLLM 텍스트/JSON/토큰 계산 서버
- `scripts/run_docling_server.sh`, `scripts/run_glm_ocr_server.sh`, `scripts/run_qwen3_8b_server.sh`, `scripts/run_qwen3_32b_server.sh`, `scripts/run_qwen3_32b_vllm_server.sh`로 개별 실행할 수 있다.
- `scripts/run_all_model_servers.sh`는 `DOC2SPEC_QWEN3_32B_BACKEND` 값에 따라 `Qwen3 32B transformers` 또는 `Qwen3 32B vLLM` 중 하나를 선택해 일괄 실행한다.
- 메인 API는 `DOC2SPEC_DOCLING_SERVER_URL`, `DOC2SPEC_GLM_OCR_SERVER_URL`, `DOC2SPEC_QWEN3_SERVER_URL`이 설정되면 내부 로컬 모델 대신 상시 구동 중인 서버를 호출한다.
- `Qwen3 32B transformers`와 `Qwen3 32B vLLM`은 동일한 GPU와 포트를 사용하므로 동시에 띄우지 않는다.

### 공통 데이터 저장 구조
- 접수 메타데이터: `extraction_case`, `case_document`
- 조직/규칙 마스터: `org_unit`, `classification_schema`, `classification_value`, `field_definition`, `field_rule`
- 프롬프트/키워드 메타: `prompt_template`, `field_prompt_metadata`
- 추출 결과: `project_extraction_result`

### 현업 입력 자산
- `infra/db/keyword_assets.py`가 현업 전달 포맷과 내부 DB 구조 간 변환 책임을 가진다.
- `sample_data/고차/hcb_keyword_input_template.xlsx`와 `sample_data/회전/rotating_keyword_input_template.xlsx`는 현업 전달용 샘플 포맷이다.
- `sample_data/고차/PromptManager.py`, `sample_data/고차/fupsheet_service.py`, `sample_data/회전/genai_prompts.py`, `sample_data/회전/ispec_worker.py`는 참고 구현이며, 런타임 코드가 직접 의존하지 않는다.

## 7. 환경변수 설정

기본 설정은 `.env`로 주입하며, 접두어는 모두 `DOC2SPEC_`를 사용한다.

| 변수명 | 설명 | 기본값 |
| --- | --- | --- |
| `DOC2SPEC_APP_NAME` | 애플리케이션 이름 | `doc2spec` |
| `DOC2SPEC_ENVIRONMENT` | 실행 환경 | `local` |
| `DOC2SPEC_DEBUG` | 디버그 모드 | `false` |
| `DOC2SPEC_DATABASE_URL` | PostgreSQL 연결 문자열 | `postgresql+psycopg://postgres:00000000@node.hd-aic.com:30207/postgres` |
| `DOC2SPEC_MODELS_ROOT` | 모델 루트 디렉토리 | `/home/a524405/models` |
| `DOC2SPEC_DOCLING_ARTIFACTS_PATH` | Docling 아티팩트 경로 | `/home/a524405/models/docling` |
| `DOC2SPEC_GLM_OCR_MODEL_PATH` | GLM-OCR 모델 경로 | `/home/a524405/models/glm-ocr` |
| `DOC2SPEC_QWEN3_MODEL_PATH` | Qwen3 모델 경로 | `/home/a524405/models/qwen3-8b` |
| `DOC2SPEC_QWEN3_32B_MODEL_PATH` | Qwen3 32B 모델 경로 | `/home/a524405/models/qwen3-32b` |
| `DOC2SPEC_DOCLING_SERVER_URL` | Docling 서버 URL | `None` |
| `DOC2SPEC_GLM_OCR_SERVER_URL` | GLM-OCR 서버 URL | `None` |
| `DOC2SPEC_QWEN3_SERVER_URL` | Qwen3 서버 URL | `None` |
| `DOC2SPEC_QWEN3_8B_SERVER_URL` | Qwen3 8B 비교용 서버 URL | `http://127.0.0.1:8213` |
| `DOC2SPEC_QWEN3_32B_SERVER_URL` | Qwen3 32B 비교용 서버 URL | `http://127.0.0.1:8214` |
| `DOC2SPEC_QWEN3_32B_BACKEND` | `run_all_model_servers.sh`에서 사용할 32B 구현 (`transformers` 또는 `vllm`) | `transformers` |
| `DOC2SPEC_USE_OFFLINE_MODELS` | 오프라인 모델 사용 여부 | `true` |
| `DOC2SPEC_FORMAT_PROMPT_PATH` | 공통 응답 스키마 fallback 프롬프트 경로 | `/home/a524405/doc2spec/format_prompt.txt` |
| `DOC2SPEC_SAMPLE_DATA_DIR` | 샘플 문서/자산 경로 | `/home/a524405/doc2spec/sample_data` |
| `DOC2SPEC_ENABLE_GLM_OCR_FALLBACK` | OCR fallback 사용 여부 | `true` |
| `DOC2SPEC_DOCUMENT_TEXT_MIN_LENGTH` | OCR fallback 전환 기준 길이 | `400` |
| `DOC2SPEC_QWEN3_MAX_INPUT_TOKENS` | 상세 추출 프롬프트 입력 토큰 예산 | `12000` |
| `DOC2SPEC_QWEN3_MAX_NEW_TOKENS` | Qwen3 기본 생성 토큰 수 | `1536` |
| `DOC2SPEC_QWEN3_MAX_PARALLEL_CALLS` | 상세 추출 최대 병렬 호출 수 | `3` |
| `DOC2SPEC_GLM_OCR_DEVICE_MAP` | GLM-OCR device map | `auto` |
| `DOC2SPEC_QWEN3_DEVICE_MAP` | Qwen3 device map | `auto` |
| `DOC2SPEC_MODEL_TORCH_DTYPE` | 모델 로딩 dtype | `auto` |
| `DOC2SPEC_QWEN_VLLM_TENSOR_PARALLEL_SIZE` | Qwen3 32B vLLM tensor parallel 크기 | `2` |
| `DOC2SPEC_QWEN_VLLM_GPU_MEMORY_UTILIZATION` | Qwen3 32B vLLM GPU 메모리 사용률 | `0.92` |
| `DOC2SPEC_QWEN_VLLM_MAX_MODEL_LEN` | Qwen3 32B vLLM 최대 컨텍스트 길이 | `32768` |
| `DOC2SPEC_QWEN_VLLM_DTYPE` | Qwen3 32B vLLM dtype | `auto` |

### 예시 `.env`
```dotenv
DOC2SPEC_APP_NAME=doc2spec
DOC2SPEC_ENVIRONMENT=local
DOC2SPEC_DEBUG=true
DOC2SPEC_DATABASE_URL=postgresql+psycopg://postgres:00000000@node.hd-aic.com:30207/postgres
DOC2SPEC_DOCLING_ARTIFACTS_PATH=/home/a524405/models/docling
DOC2SPEC_GLM_OCR_MODEL_PATH=/home/a524405/models/glm-ocr
DOC2SPEC_QWEN3_MODEL_PATH=/home/a524405/models/qwen3-8b
DOC2SPEC_QWEN3_32B_MODEL_PATH=/home/a524405/models/qwen3-32b
DOC2SPEC_DOCLING_SERVER_URL=http://127.0.0.1:8211
DOC2SPEC_GLM_OCR_SERVER_URL=http://127.0.0.1:8212
DOC2SPEC_QWEN3_SERVER_URL=http://127.0.0.1:8213
DOC2SPEC_QWEN3_8B_SERVER_URL=http://127.0.0.1:8213
DOC2SPEC_QWEN3_32B_SERVER_URL=http://127.0.0.1:8214
DOC2SPEC_QWEN3_32B_BACKEND=transformers
DOC2SPEC_FORMAT_PROMPT_PATH=/home/a524405/doc2spec/format_prompt.txt
DOC2SPEC_SAMPLE_DATA_DIR=/home/a524405/doc2spec/sample_data
DOC2SPEC_ENABLE_GLM_OCR_FALLBACK=true
DOC2SPEC_DOCUMENT_TEXT_MIN_LENGTH=400
DOC2SPEC_QWEN3_MAX_INPUT_TOKENS=12000
DOC2SPEC_QWEN3_MAX_NEW_TOKENS=1536
DOC2SPEC_QWEN3_MAX_PARALLEL_CALLS=3
DOC2SPEC_GLM_OCR_DEVICE_MAP=auto
DOC2SPEC_QWEN3_DEVICE_MAP=auto
DOC2SPEC_MODEL_TORCH_DTYPE=auto
DOC2SPEC_QWEN_VLLM_TENSOR_PARALLEL_SIZE=2
DOC2SPEC_QWEN_VLLM_GPU_MEMORY_UTILIZATION=0.92
DOC2SPEC_QWEN_VLLM_MAX_MODEL_LEN=32768
DOC2SPEC_QWEN_VLLM_DTYPE=auto
```

## 10. 실행방법

### 10.1 가상환경과 의존성 설치
```bash
cd /home/a524405/doc2spec
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

`Qwen3 32B vLLM` 서버를 사용할 계획이면 vLLM extra도 함께 설치한다.
```bash
cd /home/a524405/doc2spec
source .venv/bin/activate
pip install -e ".[dev,vllm]"
```

### 10.2 환경변수 준비
```bash
cp .env.example .env
```

필요 시 `.env`에서 DB 주소와 모델 경로를 현재 환경에 맞게 수정한다.

### 10.3 모델 서버 실행
개별 실행:
```bash
cd /home/a524405/doc2spec
./scripts/run_docling_server.sh
./scripts/run_glm_ocr_server.sh
./scripts/run_qwen3_8b_server.sh
./scripts/run_qwen3_32b_server.sh
./scripts/run_qwen3_32b_vllm_server.sh
```

일괄 실행:
```bash
cd /home/a524405/doc2spec
./scripts/run_all_model_servers.sh
```

`run_all_model_servers.sh`에서 `Qwen3 32B vLLM`을 선택하려면:
```bash
cd /home/a524405/doc2spec
export DOC2SPEC_QWEN3_32B_BACKEND=vllm
./scripts/run_all_model_servers.sh
```

`Qwen3 32B transformers`로 되돌리려면:
```bash
cd /home/a524405/doc2spec
export DOC2SPEC_QWEN3_32B_BACKEND=transformers
./scripts/run_all_model_servers.sh
```

기본 포트:
- Docling: `127.0.0.1:8211`
- GLM-OCR: `127.0.0.1:8212`
- Qwen3 8B: `127.0.0.1:8213`
- Qwen3 32B transformers: `127.0.0.1:8214`
- Qwen3 32B vLLM: `127.0.0.1:8214`

헬스 체크:
```bash
curl http://127.0.0.1:8211/health
curl http://127.0.0.1:8212/health
curl http://127.0.0.1:8213/health
curl http://127.0.0.1:8214/health
```

`Qwen3 32B vLLM`은 `Qwen3 32B transformers`와 동일한 포트와 GPU를 사용하므로, 각 실행 스크립트는 반대편 32B 세션이 있으면 먼저 종료한 뒤 새 backend를 띄운다.

중지:
```bash
cd /home/a524405/doc2spec
./scripts/stop_model_servers.sh
```

메인 API가 모델 서버를 사용하도록 `.env`를 설정한다.
```dotenv
DOC2SPEC_DOCLING_SERVER_URL=http://127.0.0.1:8211
DOC2SPEC_GLM_OCR_SERVER_URL=http://127.0.0.1:8212
DOC2SPEC_QWEN3_SERVER_URL=http://127.0.0.1:8213
```

`Qwen3 32B`를 메인 API에 붙이고 싶으면 `DOC2SPEC_QWEN3_SERVER_URL=http://127.0.0.1:8214`로 변경한다.

`Qwen3 32B vLLM`을 메인 API에 붙일 때도 동일하게 `DOC2SPEC_QWEN3_SERVER_URL=http://127.0.0.1:8214`를 사용한다. 대신 `8214`에서 실제로 떠 있는 구현이 `vllm`이어야 한다.

### 10.4 API 서버 실행
```bash
cd /home/a524405/doc2spec
source .venv/bin/activate
uvicorn doc2spec.api.app:create_app --factory --host 127.0.0.1 --port 8010 --reload
```

`8000` 포트가 사내 JupyterHub와 바인딩된 환경이라면 애플리케이션은 `8010` 같은 별도 포트를 사용하는 편이 안전하다.

### 10.5 상태 확인
```bash
curl http://127.0.0.1:8010/health
```

### 10.6 케이스 접수 호출 예시
```bash
curl -X POST http://127.0.0.1:8010/api/v1/cases \
  -F "company=HD현대일렉트릭" \
  -F "department=전력기기 고압차단기설계" \
  -F "team=고압차단기설계팀" \
  -F "files=@sample_data/고차/05 - Vedlegg A Arbeidsbeskrivelse (1).pdf" \
  -F "files=@sample_data/고차/05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf"
```

### 10.7 동기 추출 호출 예시
```bash
curl -X POST http://127.0.0.1:8010/api/v1/extractions/run \
  -F "company=HD현대일렉트릭" \
  -F "department=전력기기 고압차단기설계" \
  -F "team=고압차단기설계팀" \
  -F "files=@sample_data/고차/05 - Vedlegg A Arbeidsbeskrivelse (1).pdf" \
  -F "files=@sample_data/고차/05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf"
```

### 10.8 규칙 엑셀 업로드 호출 예시
```bash
curl -X POST http://127.0.0.1:8010/api/v1/rules/import \
  -F "company=HD현대일렉트릭" \
  -F "department=전력기기 고압차단기설계" \
  -F "team=고압차단기설계팀" \
  -F "replace_existing=false" \
  -F "workbook=@sample_data/고차/hcb_keyword_input_template.xlsx"
```

### 10.9 테스트 실행
```bash
cd /home/a524405/doc2spec
source .venv/bin/activate
pytest -q tests/unit tests/integration
```

### 10.10 Swagger 테스트 절차
1. 서버를 `8010` 포트로 실행한다.
2. 브라우저에서 `http://127.0.0.1:8010/docs`로 접속한다.
3. 먼저 `GET /health`를 실행해 프로세스 상태를 확인한다.
4. `POST /api/v1/rules/import`에서 팀에 맞는 샘플 워크북을 업로드해 규칙 적재가 되는지 확인한다.
5. `POST /api/v1/extractions/run`에서 샘플 PDF 2건을 업로드해 추출 결과를 확인한다.

#### Swagger에서 넣을 값 예시
- `company`: `HD현대일렉트릭`
- `department`: `전력기기 고압차단기설계`
- `team`: `고압차단기설계팀`
- `workbook`: `sample_data/고차/hcb_keyword_input_template.xlsx`
- `files`:
  - `sample_data/고차/05 - Vedlegg A Arbeidsbeskrivelse (1).pdf`
  - `sample_data/고차/05a - Vedlegg A1 - Teknisk spesifikasjon - Vestfjorddalen transformatorstasjon (1).pdf`

#### 원격 VM에서 브라우저로 확인할 때
- VM 내부에서 서버를 `127.0.0.1:8010`으로 실행한다.
- 로컬 브라우저에서 직접 접근할 수 없는 환경이면 SSH 또는 IAP 터널로 `8010` 포트를 전달한다.
- 터널 연결 후 로컬 브라우저에서 `http://127.0.0.1:8010/docs`로 접속한다.

#### Swagger 테스트 권장 순서
1. `GET /health`
2. `POST /api/v1/rules/import`
3. `POST /api/v1/extractions/run`
4. 필요 시 `POST /api/v1/cases`

### 10.11 모델 기능 단위 엔드포인트
- `POST /api/v1/model-runtime/docling/convert-markdown`
  - 입력: PDF 파일 1건
  - 출력: `markdown`, `elapsed_ms`
- `POST /api/v1/model-runtime/docling/convert-lossless-json`
  - 입력: PDF 파일 1건
  - 출력: `lossless_json`, `elapsed_ms`
- `POST /api/v1/model-runtime/glm-ocr/recognize`
  - 입력: 이미지 파일 1건, 선택 `prompt`
  - 출력: `text`, `elapsed_ms`
- `POST /api/v1/model-runtime/qwen3-8b/generate-text`
- `POST /api/v1/model-runtime/qwen3-8b/generate-json`
- `POST /api/v1/model-runtime/qwen3-8b/estimate-text-tokens`
- `POST /api/v1/model-runtime/qwen3-8b/estimate-message-tokens`
- `POST /api/v1/model-runtime/qwen3-32b/generate-text`
- `POST /api/v1/model-runtime/qwen3-32b/generate-json`
- `POST /api/v1/model-runtime/qwen3-32b/estimate-text-tokens`
- `POST /api/v1/model-runtime/qwen3-32b/estimate-message-tokens`

예시:
```bash
curl -X POST http://127.0.0.1:8010/api/v1/model-runtime/docling/convert-markdown \
  -F "file=@sample_data/회전/HIMSEN_ispec_test.pdf"
```

```bash
curl -X POST http://127.0.0.1:8010/api/v1/model-runtime/docling/convert-lossless-json \
  -F "file=@sample_data/회전/HIMSEN_ispec_test.pdf"
```

예상 응답 예시:
```json
{
  "file_name": "HIMSEN_ispec_test.pdf",
  "elapsed_ms": 842.17,
  "lossless_json": {
    "schema_name": "doc2spec.docling.lossless.v1",
    "source_file": "HIMSEN_ispec_test.pdf",
    "pages": [
      {
        "page_number": 1,
        "items": [
          {
            "item_type": "heading",
            "text": "GENERAL REQUIREMENTS"
          },
          {
            "item_type": "paragraph",
            "text": "The generator shall operate at 60 Hz and 690 V."
          }
        ]
      }
    ],
    "text_content": "GENERAL REQUIREMENTS The generator shall operate at 60 Hz and 690 V."
  }
}
```

```bash
curl -X POST http://127.0.0.1:8010/api/v1/model-runtime/qwen3-32b/estimate-text-tokens \
  -H "Content-Type: application/json" \
  -d '{"text":"hello world from doc2spec"}'
```

```bash
curl -X POST http://127.0.0.1:8010/api/v1/model-runtime/qwen3-8b/generate-text \
  -H "Content-Type: application/json" \
  -d '{
    "messages":[
      {"role":"system","content":"You are a concise assistant."},
      {"role":"user","content":"Return one short sentence."}
    ],
    "max_new_tokens":64,
    "enable_thinking":false
  }'
```

최종 업데이트 날짜: 2026-04-15
