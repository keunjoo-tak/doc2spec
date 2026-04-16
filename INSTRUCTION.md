# Version1
## 과제 설명
제조산업 설계부서에서 사용하는 고객 요구 스펙, 국제 표준, 사내 표준, 기술 문서, PDF 자료 등을 AI가 이해하고, 설계 표준 양식 작성에 필요한 값을 자동으로 추출·정리하는 온프레미스 기반 서비스를 개발

## 배경
설계 엔지니어는 실제 설계에 필요한 값을 찾기 위해 수십 개의 파일과 수천 페이지의 PDF를 직접 검토해야 한다. 이 과정은 반복적이고 시간이 많이 들며, 피로 누적에 따른 휴먼에러와 해석 편차를 유발

### 서비스 목적
- 문서 내 필요한 설계값을 자동 추출
- 추출 결과의 정확성과 일관성 확보
- 설계 표준 양식 자동 작성 지원
- 반복 업무와 문서 검토 시간을 대폭 절감
- 민감 정보 보호를 위해 외부 클라우드/API 없이 사내 서버에서 운영

### 제약사항
- 외부 생성형 AI API 및 클라우드 서비스 사용 불가
- 온프레미스 환경에서 동작해야 함
- 제한된 GPU/CPU/메모리 자원 내에서 운영 가능해야 함
- 국가핵심기술 및 사내 민감 문서를 안전하게 처리해야 함

### 핵심 요구사항
- 높은 정확도와 재현성
- 추출 근거의 설명 가능성
- 사내 표준 및 부서별 룰 반영 가능
- 제한 자원 환경에서의 안정적 성능

### 기술적 목표 
Gemini는 모델만이 아니라, 문서 파싱, OCR, 레이아웃 복원, 테이블/차트 처리, 긴 문맥 처리, 후처리까지 묶인 제품형 스택입니다. 대신 **A100 8장**이 있으면, 현재 공개된 오픈소스 중 성능이 좋은 **문서 파서 + 전문 OCR/VLM + 대형 추출 LLM**을 조합해 **실무적으로 매우 근접한 온프레미스 문서 이해 시스템**은 만들 수 있음. **“한 모델로 다 처리”가 아니라, 계층형 앙상블**구조.

## 초기 아이디어
### 내가 권하는 목표 아키텍처

#### 1) 포맷 수집·정규화 계층
입력은 PDF, DOCX, PPTX, XLSX, PNG/JPEG/TIFF, HTML로 받습니다. 첫 단계는 **Docling**으로 통일합니다. 이유는 단순합니다. 지원 포맷 폭이 넓고, PDF 레이아웃/읽기 순서/테이블/수식/이미지 분류까지 갖춘 \*\*통합 문서 표현(`DoclingDocument`)\*\*을 만들 수 있으며, 로컬·에어갭 환경 지원이 명시돼 있기 때문입니다. 이 단계의 출력은 원본 보존형 JSON + Markdown + page-level assets입니다.

#### 2) PDF/이미지 라우팅 계층
모든 문서를 바로 LLM에 던지지 말고 페이지 단위로 분기합니다.
디지털 PDF는 **Docling 우선**으로 처리합니다. 스캔본, 저해상도, 왜곡, 도장, 회전, 다단 편집, 복잡 표, 수식이 많은 페이지는 **PaddleOCR-VL-1.5** 또는 **PP-StructureV3**로 넘깁니다. PaddleOCR-VL-1.5는 문서 파싱용 0.9B VLM으로 109개 언어, 텍스트·표·수식·차트·seal 인식을 강조하고 있고, 최신 릴리스에서는 OmniDocBench v1.5 기준 94.5%를 내세웁니다. PP-StructureV3는 레이아웃, 표, 수식, 차트 이해, 읽기 순서 복원, Markdown 변환을 제공하고 공개 비교표에서도 강한 편입니다.

#### 3) 구조화 문서 파싱 계층
이 계층의 목적은 “텍스트 추출”이 아니라 **문서 구조 복원**입니다. 최소 출력 단위는 다음처럼 잡는 것이 좋습니다.
* block: heading / paragraph / list / caption / footer / header / table / formula / figure / chart / stamp
* geometry: bbox, polygon, page, reading_order
* semantics: section path, parent-child relation
* payload: markdown/html/cells/latex/svg/image_crop

이렇게 해두면 이후 추출 모델이 “문서 전체를 통으로 읽는” 대신, **구조 보존된 단위**를 기반으로 안정적으로 JSON을 만듭니다. Docling과 PaddleOCR 계열이 모두 JSON/Markdown/레이아웃 정보를 제공하므로 이 설계가 자연스럽습니다.

#### 4) 테이블 전용 계층
Gemini와 격차가 가장 크게 나는 부분이 표와 cross-page table입니다. 여기는 **문서 본문 추출 파이프라인과 분리**해야 합니다.
기본은 **PP-StructureV3 / PaddleOCR-VL-1.5**로 table structure를 복원하고, 결과를 HTML table + cell grid + span 정보로 저장합니다. 최신 PaddleOCR 릴리스는 cross-page table merging과 multi-level heading reconstruction도 언급합니다. 그 후 표는 별도 규칙 엔진으로 정규화해서 JSON으로 저장합니다. 표 추출 결과를 다시 대형 LLM에 맡기는 건 마지막 단계여야 합니다.

#### 5) 차트·도면·구조화 그래픽 계층
도면, 공정도, 블록도, 차트 같은 비정형 그래픽은 일반 OCR보다 **전문 그래픽 파서**가 낫습니다. 여기에는 **dots.ocr의 최신 계열인 dots.mocr**를 별도 lane으로 두는 게 좋습니다. 이 계열은 구조화 그래픽을 **직접 SVG 코드**로 변환하는 방향을 내세우고 있고, 문서 파싱 외에 chart/diagram/logo/chemical formula 같은 structured graphics 파싱을 강하게 밀고 있습니다. 저장 포맷을 SVG + semantic caption JSON으로 잡으면 후속 검색/질의 품질이 올라갑니다. 리포지토리 라이선스도 MIT입니다.

#### 6) 멀티모달 추론 계층
이 계층의 주력은 **Qwen2.5-VL-72B**를 권합니다. 이 모델은 문서/차트/그래픽/레이아웃 분석, 좌표 기반 localization, 스캔/폼/표의 structured output을 공식적으로 강조하고 있고, 모델 카드의 공개 수치상 DocVQA, ChartQA, OCRBench 계열도 강합니다. 이 모델은 “OCR 대체”가 아니라, 앞단 파서가 만든 구조를 읽고 **애매한 영역을 해석하는 second-pass VLM**으로 쓰는 게 가장 효율적입니다.

여기서 중요한 패턴은 이겁니다. **원본 페이지 이미지 + 구조 JSON + table HTML + figure crop + 질의 스키마**를 함께 넣어 “이 페이지의 표 2를 제품 스펙 JSON으로 변환하라”처럼 제한된 작업만 시킵니다. 이 방식이 “PDF 통으로 넣고 알아서 해라”보다 훨씬 안정적입니다.

#### 7) 텍스트 추론·정규화 계층
최종 JSON 생성과 검증은 **Qwen3-32B**를 권합니다. Qwen3는 최신 세대이고, reasoning / instruction-following / agent 능력 / 다국어를 강조

역할은 다음 두 가지입니다.

1. page/chunk별 후보 JSON 생성
2. 후보 JSON 병합 + 스키마 검증 + 충돌 해소 + confidence 산정

즉, “문서 이해”는 앞단에서 하고, Qwen3는 **정책적 정규화와 business schema 정착**에 집중

#### Gemini와 비슷하게 보이게 만드는 핵심 기능

Gemini처럼 보이게 하려면 “OCR 정확도”보다 **중간 표현 설계**가 더 중요합니다.

- 첫째, **문서 그래프(Document Graph)** 를 만드세요. 노드는 페이지, 블록, 표, 셀, 그림, 캡션, 섹션입니다. 엣지는 `contains`, `caption_of`, `continues_on_next_page`, `references`, `derived_from`입니다. 이걸 만들면 “3페이지 표 2와 4페이지 continuation을 합쳐 고객 요구사항 JSON으로 변환” 같은 작업이 쉬워집니다.

- 둘째, **표는 HTML + cell grid + normalized JSON**의 3중 저장을 하세요. LLM은 HTML 표를 잘 읽지만, 시스템은 cell grid가 있어야 검증과 재현이 됩니다.

- 셋째, **그림/도면은 caption만 저장하지 말고 crop + OCR + SVG/region metadata**를 같이 저장하세요. 그래야 후속 추출에서 “도면 속 치수만 재해석” 같은 작업이 가능합니다.

- 넷째, **LLM에게 원본 전체를 던지지 말고, candidate evidence를 함께 넣는 방식**으로 설계하세요. `evidence_spans`, `page_refs`, `bbox_refs`, `table_cell_refs`가 있는 JSON을 만들고, Qwen3는 그 증거를 토대로 최종 정답만 만들게 해야 hallucination이 줄어듭니다.

# Version2
## 변경 사항
기존(사용 불가): Docling + PaddleOCR-VL/PP-StructureV3 + Qwen2.5-VL + Qwen3 
개선: Docling + (Repair/Format Normalize) + GLM-OCR  + Qwen3

## 요구사항

### 1) 여러 포맷 동시 접수
이 조건 때문에 **Docling 유지**는 타당합니다. PDF/DOCX/XLSX/PPTX/이미지 정규화에 강하기 때문입니다. 다만 HWP는 공식 지원 목록에 없으므로, **HWP/HWPX는 별도 전처리 계층**이 반드시 필요합니다. 여기서 `pyhwp`는 HWP v5 파싱과 실험적 변환을 제공하지만 AGPL이고, HWPX 파서는 오픈소스가 있어도 상용 사용 조건을 별도 확인해야 합니다.

### 2) 양식이 제각각
이 조건에서는 **범용 VLM 하나로 끝내려는 접근이 불리**합니다. 다양한 레이아웃에서는 구조 파싱 전용 모델이 더 안정적입니다. GLM-OCR, PaddleOCR-VL-1.5, PP-StructureV3가 여기서 유리합니다.

### 3) 계층, 복잡한 표, 도면/이미지 포함
표/계층 구조가 중요하면 PP-StructureV3 또는 FireRed-OCR의 가치가 올라갑니다. 도면/차트/그래픽 해석 비중이 높아지면 dots.mocr 같은 후보도 검토할 수 있지만, 현재 목표가 “특정 설계값 추출”이라면 우선순위는 낮습니다. dots.mocr는 SVG까지 생성하는 강점이 있지만, 값 추출 중심 업무에는 다소 과한 편입니다.

### 4) 스캔 PDF, 손상 PDF
이건 PaddleOCR-VL-1.5 계열이 특히 강합니다. 다만 OCR 이전에 `mutool clean` 또는 qpdf 같은 **복구 단계**를 두는 것이 더 중요합니다. 이 단계가 없으면 좋은 모델을 써도 입력 자체가 무너질 수 있습니다.

### 5) 여러 문서를 함께 이해해 계산/선택
이건 OCR 모델의 영역이 아니라 **후단 reasoning engine의 영역**입니다. 따라서 Qwen3는 유지할 가치가 큽니다. 반면 Qwen2.5-VL은 메인 OCR보다는 fallback visual checker나 예외 처리 전용으로 두는 편이 더 합리적입니다. Qwen3는 일반 reasoning/지시 이행 쪽이 강하고, Qwen2.5-VL은 범용 문서·다이어그램 이해는 좋지만 특화 OCR 엔진을 대체하는 위치는 아닙니다.

### 6) 복수 파일 + 회사/부서/팀 입력 → 팀별 정의 규칙 기반 추출 API
- 요청
multipart file uploads
company
department
team
optional: request_options
#### team은 단순 분류값이 아니라 정책 키
company + department + team 조합으로 추출 정책 세트를 조회
- 어떤 키워드를 뽑을지
- 어떤 문서를 우선 볼지
- 어떤 규칙을 적용할지
- 어떤 예외사항을 고려할지
- 어떤 출력 포맷을 사용할지
#### 요청 단위를 case로 관리
한 번의 API 요청마다 case_id를 생성합니다.
이 case에는 다음이 연결
- 입력 파일 목록
- 조직 정보
- 적용 룰셋 버전
- 사용한 모델 버전
- 처리 로그
- 결과 JSON

### 7) 팀별 추출 키워드/정의/예외/암묵지를 양식으로 받아 LLM에 함께 넣는 구조
팀별 추출 키워드/정의/예외/암묵지를 양식으로 받아 LLM에 함께 넣는 구조

#### 현업이 주는 정보
- 추출 대상 키워드
- 키워드 정의
- 유사 표현
- 값 형식
- 단위
- 우선순위
- 예외 규칙
- 문서 해석 팁
- 암묵지
- 자주 틀리는 케이스
- 특정 고객사/부서 특이사항
따라서 구조화된 Rule/Knowledge Schema가 필요

#### A. Extraction Profile
팀 단위 추출 프로필
#### B. Extraction Field
추출 필드 정의
#### C. Extraction Logic
키워드별 추출 로직
#### D. Tacit Knowledge
암묵지/예외 팁
#### D. Tacit Knowledge
암묵지/예외 팁

#### LLM 입력 방식
“현업 지식을 그대로 프롬프트에 다 넣는 것”이 아니라,
요청에 필요한 필드와 규칙만 선택해서 주입
즉:
- 팀 프로필 조회
- 이번 요청에서 필요한 필드셋 조회
- 필드별 관련 규칙/암묵지 검색
- 필요한 내용만 압축해서 prompt context 생성

### 8) 병렬처리·동시성·대용량 추론 안정화 구조
문서 크기와 프롬프트 길이가 크고, 입력 파일 수가 다양하면 한 번에 통짜로 LLM에 넣는 구조는 거의 반드시 불안정해집니다.
따라서 분할-병렬-통합 구조가 필요
#### 기본 원칙
- 원칙 1
문서 전체를 한 번에 넣지 않는다.
- 원칙 2
문서 파싱과 필드 추출을 분리한다.
- 원칙 3
필드별로 필요한 문맥만 넣는다.
- 원칙 4
병렬 태스크 결과를 마지막에 통합한다.
#### 병렬화 단위
- A. 파일 단위 병렬화
여러 파일을 동시에 전처리/파싱
- B. 필드 단위 병렬화
여러 키워드 추출을 동시에 수행
- C. 제품/type 단위 병렬화
복수 제품이 식별되면 제품별로 추출 수행

파일 병렬화 + 필드 병렬화를 우선 적용하고, 제품/type 분리는 2차로 적용

#### 동시성 제어 장치
- 1) Job Queue
Celery
Dramatiq
Arq
- 2) GPU Worker Pool
모델별 worker pool을 분리합니다.
예:
OCR worker pool
main LLM worker pool
fallback VLM worker pool
- 3) Concurrency Limit
한 요청이 전체 GPU를 독점하지 못하게 제한합니다.
예:
case당 동시 추론 수 제한
사용자/팀당 동시 요청 수 제한
페이지 수 초과 시 batch scheduling
- 4) Token Budget Planner
요청마다 토큰 예산을 계산해서 chunking 전략을 바꿔야 합니다.
예:
문서 수 많음 → 필드별 좁은 검색
프롬프트 길이 큼 → rule summary 압축 후 주입
복수 제품 많음 → 제품별 2단계 추출로 분리
- 5) Retry / Fallback
OCR 실패 시 fallback OCR
context 초과 시 finer chunk 재시도
LLM JSON 실패 시 structured retry
일부 필드 실패 시 partial success 반환

### 복수 제품 / type별 추출 구조
#### 기본 개념
문서 입력 결과는 항상 아래 둘 중 하나
- single-product case
- multi-product/type case
시스템은 먼저 이걸 판별하고 병렬처리 기준으로 활용하고, 최종 아웃풋 생성시에도 활용해야 함.


## IO
### 입력:
- 복수 파일
- 회사
- 부서
- 팀

### 처리:
- 팀별로 사전 정의된 추출 키워드/규칙/암묵지 적용
- 문서 묶음 전체를 해석
- 단일 제품 또는 복수 제품/type 단위로 설계값 추출

### 출력:
- 정의된 JSON 포맷으로 반환

## 1. 1차 개발 목표 재정의
- 문서 묶음 기반 추출 API
- 팀별 추출 규칙/암묵지 관리 구조
- 대용량 문서/프롬프트 대응 추론 오케스트레이션
- 단일 제품/복수 제품/type 분해 추출 구조

“팀별 추출 정책을 동적으로 주입받아, 복수 문서를 대상으로 제품 단위 설계값을 구조화해 반환하는 문서 이해 API 엔진”

## 2. 초기 서비스 아키텍처
- API Gateway
- Intake Service
- Normalization Service
- Extraction Orchestrator
- Knowledge/Rule Service
- LLM Inference Service

보조로 아래 저장소가 필요
- Object Storage
- Metadata DB
- Rule/Knowledge DB
- Cache/Queue

## 초기 FastAPI 레포
app/
  main.py
  api/
    v1/
      extraction.py
      profiles.py
      jobs.py
  core/
    config.py
    logging.py
    security.py
  domain/
    models/
      case.py
      document.py
      profile.py
      extraction_result.py
    schemas/
      request.py
      response.py
  services/
    intake_service.py
    normalization_service.py
    parsing_service.py
    retrieval_service.py
    extraction_service.py
    product_grouping_service.py
    rule_service.py
    llm_service.py
    aggregation_service.py
  pipelines/
    planners/
      request_planner.py
    tasks/
      parse_tasks.py
      extract_tasks.py
      merge_tasks.py
    orchestrators/
      extraction_orchestrator.py
  repositories/
    case_repository.py
    profile_repository.py
    result_repository.py
  workers/
    celery_app.py
    tasks.py
  prompts/
    system/
    field_templates/
  utils/
    pdf_utils.py
    hwp_utils.py
    token_utils.py
    json_utils.py

## 현실적인 1차 구현 범위
- PDF/DOCX/XLSX 우선 지원
- company/department/team 기반 프로필 조회
- 복수 파일 입력
- 팀별 필드 추출
- 단일/복수 제품 구분
- evidence 포함 JSON 반환
- 비동기 job 처리
- partial success 지원

### 전체 흐름
API 요청 수신 → 파일 저장 및 case 생성 → 포맷 정규화 → 문서 구조 파싱 → 팀별 규칙/암묵지 조회 → 추출 계획 수립 → 병렬 추출 → 제품/type별 통합 → 결과 JSON 반환
**프롬프트 중심 설계가 아니라 프로필/룰 중심 설계**
**단일 제품 문서도 결국 제품 1개인 multi-product 구조로 표현**

# Version3
## 피드백
- 팀별로 수백개의 키워드에 대한 값을 작성해야 하며 지속적으로 추가되고 수정될 수 있는 항목이기 때문에 rule_based_extractor는 사용할 수 없는 모듈임. 앞선 전처리 및 구조화 과정을 거쳐 산출된 원문의 내용과 구조를 복원한 정보를 LLM(Qwen3)에 전달하여 정해진 양식에 맞춰 추출할 수 있도록 로직 수정이 필요함. 또한 부서별 특성에 맞게 LLM이 문서들을 종합적으로 이해하여 설계 엔지니어에게 필요한 설계값들을 정확하게 생성해야 하며, 부서별로 추출하고자 하는 필드, 설명, 정의, 타입 판별 기준, 추출 규칙 및 예외사항, 암묵지 등 각 부서별 추출 규칙이나 방식은 상이하지만 Backend에서 공통적으로 적용할 수 있도록 DB테이블을 설계해야 함. 

### 상황 예시
상황 : 
A 부서는 조선 전장설계 부문이고, 다양한 문서가 입력되면 전장설계 관련 키워드에 대한 값을 생성해. 
B 부서는 전력기기 회전기설계 부문이고, 설비유형(발전기, 전동기)인지 구분하고, 판별된 유형의 기준에 맞춰 설계값을 추출해야 해. C 부서는 전력기기 고압차단기설계 부문이고, 문서에 다루고 있는 차단기 Switchgear type('High-Voltage Switchgear Type' + 'Nominal System Voltage'의 조합)을 먼저 찾아서 판별한 후, 판별된 switchgear type의 기준에 맞춰 설계값을 추출해야 함. 
D 부서는 전력기기 변압기설계 부문이고, 하나의 프로젝트에 대한 문서들 안에서 여러 제품의 설계값이 함께 추출되어야 함. 
위와 같이 다양한 설계 부서의 담당자들이 사용하는 서비스 내에서 각 부서별로 설계값 추출 시나리오가 다른 상황. 모든 케이스를 아우르는 공통 DB 테이블설계 필요. 현재 설계 값을 추출하는데 있어서, 하나의 프로젝트 안에서 "상위 설계 대상 유형"(설비유형, Switchgear Type, 제품 type 등)을 판별하고 그 기준에 맞춰서 하나의 유형 또는 복수 유형의 설계값을 추출해야 하는 로직이 공통적으로 적용중.


## 데이터베이스
Host : node.hd-aic.com
Port : 30207
Database : postgres
Username : postgres
Password : 00000000

## 샘플 데이터
입력될 수 있는 데이터 예시는 아래와 같음. 아래는 극히 힐부이며, 회사, 부서, 팀을 관리하는 DB테이블을 만들어서 활용할 필요가 있음. 아래 샘플을 활용하여 데이터베이스에 테이블 생성. 

- 회사 : 'HD한국조선해양', 'HD현대중공업','HD현대일렉트릭', 'HD현대삼호', 'HD현대'
- 부서 : {'HD한국조선해양':'AI 가속화실'},{'HD한국조선해양':'AI PM실'},{'HD현대중공업':'기본설계1부'},{'HD현대중공업':'기본설계2부'},{'HD현대일렉트릭':'고압차단기 설계부'},{'HD현대일렉트릭':'회전기 설게부'},{'HD현대삼호':'삼호기본설계1부'},{'HD현대삼호':'삼호기본설계2부'},{'HD현대':'재무지원실'},{'HD현대':'HR지원실'}
- 팀 : {'AI 가속화실':'AI플랫폼팀'},{'AI 가속화실':'설계 PM팀'},{'기본설계1부':'설계1팀'},{'기본설계2부':'설계2팀'},{'삼호기본설계1부':'삼호설계1팀'},{'삼호기본설계1부':'삼호설계2팀'},{'고압차단기 설계부':'견적팀'},{'고압차단기 설계부':'설계팀'},{'재무지원실':'재무1팀'},{'HR지원실':'HR솔루션팀'}

## 현업이 주는 정보 DB화
### 현업이 작성해서 전달해 주는 내용을 저장할 필드 리스트
회사명, 회사코드, 부서명, 부서코드, 팀명, 팀코드,	필드명, 필드코드,	설명,	정의, 단위, 유사 표현, 우선 참조 문서, 추출 규칙, 예외사항, 암묵지, 출력 형식,	필수 여부, 다중 제품 여부, 활성화 여부,	수정일, 작성자, 등

#### 코드 규칙
회사코드, 부서코드, 팀코드, 필드코드는 규칙을 정하여 일단 임의로 생성하고, **코드 마스터 테이블**도 구성하여 사용

### 예시 테이블 구조
#### A. 조직 테이블 org_unit
| 컬럼           | 설명   |
| ------------ | ---- |
| company_code | 회사코드 |
| company_name | 회사명  |
| dept_code    | 부서코드 |
| dept_name    | 부서명  |
| team_code    | 팀코드  |
| team_name    | 팀명   |

#### B. 분류 체계 테이블 classification_schema
“이 부서는 어떤 분류를 먼저 판별해야 하는가”를 정의
예)
A: ELECTRICAL_DESIGN_CONTEXT
B: EQUIPMENT_TYPE
C: SWITCHGEAR_TYPE
D: PRODUCT_TYPE

| 컬럼                       | 설명       |
| ------------------------ | -------- |
| classification_schema_id | PK       |
| dept_code                | 부서코드     |
| classification_name      | 분류명      |
| classification_code      | 분류코드     |
| description              | 설명       |
| multi_product_yn         | 다중 제품 여부 |
| active_yn                | 활성화 여부   |

#### C. 분류값 테이블 classification_value
예)
B: GENERATOR, MOTOR
C: HV_GIS_72_5KV, HV_AIS_170KV
D: TR_MAIN_01, TR_AUX_02
| 컬럼                       | 설명       |
| ------------------------ | -------- |
| classification_value_id  | PK       |
| classification_schema_id | FK       |
| value_code               | 분류값 코드   |
| value_name               | 분류값명     |
| parent_value_code        | 상위값 필요 시 |
| description              | 설명       |
| active_yn                | 활성화 여부   |

#### D. 필드 정의 테이블 field_definition
사용자가 적은 컬럼 대부분은 여기 들어간다.
| 컬럼               | 설명       |
| ---------------- | -------- |
| field_id         | PK       |
| dept_code        | 부서코드     |
| field_code       | 필드코드     |
| field_name       | 필드명      |
| description      | 설명       |
| definition       | 정의       |
| unit             | 단위       |
| output_format    | 출력 형식    |
| required_yn      | 필수 여부    |
| multi_product_yn | 다중 제품 여부 |
| active_yn        | 활성화 여부   |
| created_by       | 작성자      |
| updated_at       | 수정일      |

#### E. 필드 규칙 테이블  field_rule
어떤 분류 유형에서 어떤 필드를 어떻게 추출할지 정의
| 컬럼                       | 설명           |
| ------------------------ | ------------ |
| field_rule_id            | PK           |
| field_id                 | FK           |
| classification_schema_id | FK           |
| classification_value_id  | FK, nullable |
| synonyms                 | 유사 표현        |
| priority_docs            | 우선 참조 문서     |
| extraction_rule          | 추출 규칙        |
| exceptions               | 예외사항         |
| tacit_knowledge          | 암묵지          |
| priority_order           | 우선순위         |
| active_yn                | 활성화 여부       |


### 부서별 예시 데이터
[
  {
    "company_name": "HD현대중공업",
    "company_code": "HDHI",
    "dept_name": "조선 전장설계",
    "dept_code": "A",
    "team_name": "선박전장기본설계팀",
    "team_code": "A01",
    "classification_name": "설계 대상 유형",
    "classification_code": "DESIGN_CONTEXT",
    "classification_value_name": "선박 전장설계 공통",
    "classification_value_code": "SHIP_ELEC_COMMON",
    "field_name": "Main Power Source",
    "field_code": "MAIN_POWER_SOURCE",
    "description": "선박 주전원 방식",
    "definition": "선박의 주요 전원 공급 방식 또는 전원 계통 구성",
    "unit": null,
    "synonyms": "주전원, 메인 파워, 주 배전 전원",
    "priority_docs": "고객 주문서 > 고객 사양문서 > 일반 사양문서 > 사내 설계 규정",
    "extraction_rule": "문서 전체에서 전원 계통, main source, power generation source 관련 표현을 찾아 대표값으로 정규화한다.",
    "exceptions": "비상전원(emergency source)은 주전원으로 간주하지 않는다.",
    "tacit_knowledge": "고객 주문서에 명시 없더라도 사양문서에 shaft generator가 명시되면 주전원 구성 후보로 포함한다.",
    "output_format": "ENUM",
    "required_yn": "Y",
    "multi_product_yn": "N",
    "active_yn": "Y",
    "updated_at": "2025-02-01 10:00:00",
    "author": "admin"
  },
  {
    "company_name": "HD현대중공업",
    "company_code": "HDHI",
    "dept_name": "조선 전장설계",
    "dept_code": "A",
    "team_name": "선박전장기본설계팀",
    "team_code": "A01",
    "classification_name": "설계 대상 유형",
    "classification_code": "DESIGN_CONTEXT",
    "classification_value_name": "선박 전장설계 공통",
    "classification_value_code": "SHIP_ELEC_COMMON",
    "field_name": "System Voltage",
    "field_code": "SYSTEM_VOLTAGE",
    "description": "주 배전 계통 정격 전압",
    "definition": "전장설계에서 기준이 되는 시스템 정격 전압",
    "unit": "V",
    "synonyms": "정격전압, 계통전압, 배전전압",
    "priority_docs": "고객 사양문서 > 국제 표준 > 일반 사양문서",
    "extraction_rule": "주배전반, distribution system, rated voltage와 함께 등장하는 값을 우선 추출한다.",
    "exceptions": "제어전원(24VDC, 110VDC)은 system voltage와 구분한다.",
    "tacit_knowledge": "440V, 690V 등 선박 표준 계통값은 문맥상 주배전반 관련 기술이면 우선 채택한다.",
    "output_format": "NUMBER",
    "required_yn": "Y",
    "multi_product_yn": "N",
    "active_yn": "Y",
    "updated_at": "2025-02-01 10:00:00",
    "author": "admin"
  }
]
[
  {
    "company_name": "HD현대일렉트릭",
    "company_code": "HDE",
    "dept_name": "전력기기 회전기설계",
    "dept_code": "B",
    "team_name": "회전기설계1팀",
    "team_code": "B01",
    "classification_name": "설계 대상 유형",
    "classification_code": "EQUIPMENT_TYPE",
    "classification_value_name": "발전기",
    "classification_value_code": "GENERATOR",
    "field_name": "Rated Output",
    "field_code": "RATED_OUTPUT",
    "description": "발전기 정격 출력",
    "definition": "발전기 운전 조건에서 보장되는 정격 출력",
    "unit": "kW",
    "synonyms": "정격출력, output, rated power",
    "priority_docs": "고객 주문서 > 고객 사양문서 > 일반 사양문서",
    "extraction_rule": "equipment type이 발전기로 판별된 경우에만 적용한다. rated output, generator output, continuous rating 표현을 우선 참조한다.",
    "exceptions": "motor output 또는 drive rating은 제외한다.",
    "tacit_knowledge": "kVA로만 표기된 경우 역률 정보가 있으면 kW로 환산 가능하나, 원문값도 별도 보관하는 것이 좋다.",
    "output_format": "NUMBER",
    "required_yn": "Y",
    "multi_product_yn": "N",
    "active_yn": "Y",
    "updated_at": "2025-02-01 10:10:00",
    "author": "admin"
  },
  {
    "company_name": "HD현대일렉트릭",
    "company_code": "HDE",
    "dept_name": "전력기기 회전기설계",
    "dept_code": "B",
    "team_name": "회전기설계1팀",
    "team_code": "B01",
    "classification_name": "설계 대상 유형",
    "classification_code": "EQUIPMENT_TYPE",
    "classification_value_name": "전동기",
    "classification_value_code": "MOTOR",
    "field_name": "Starting Method",
    "field_code": "STARTING_METHOD",
    "description": "전동기 기동 방식",
    "definition": "전동기 운전 개시 시 적용되는 기동 방식",
    "unit": null,
    "synonyms": "기동방식, starting method, starter type",
    "priority_docs": "고객 사양문서 > 고객 주문서 > 사내 설계 규정",
    "extraction_rule": "equipment type이 전동기로 판별된 경우에만 적용한다. DOL, VFD, soft starter, reactor start 등의 표현을 정규화한다.",
    "exceptions": "발전기 여자방식은 기동방식으로 처리하지 않는다.",
    "tacit_knowledge": "인버터 구동 문맥이면 VFD로 정규화한다.",
    "output_format": "ENUM",
    "required_yn": "N",
    "multi_product_yn": "N",
    "active_yn": "Y",
    "updated_at": "2025-02-01 10:10:00",
    "author": "admin"
  }
]
[
  {
    "company_name": "HD현대일렉트릭",
    "company_code": "HDE",
    "dept_name": "전력기기 고압차단기설계",
    "dept_code": "C",
    "team_name": "고압차단기설계팀",
    "team_code": "C01",
    "classification_name": "설계 대상 유형",
    "classification_code": "SWITCHGEAR_TYPE",
    "classification_value_name": "High-Voltage GIS 72.5kV",
    "classification_value_code": "HV_GIS_72_5KV",
    "field_name": "Rated Short-Time Withstand Current",
    "field_code": "RSTWC",
    "description": "정격 단시간 내전류",
    "definition": "규정된 시간 동안 설비가 견딜 수 있는 정격 전류",
    "unit": "kA",
    "synonyms": "short-time withstand current, 내전류, 1sec current, 3sec current",
    "priority_docs": "고객 사양문서 > 국제 표준 > 일반 사양문서",
    "extraction_rule": "switchgear type이 GIS이고 nominal system voltage가 72.5kV일 때 적용한다. 표, 사양표, rating section의 값을 우선 추출한다.",
    "exceptions": "peak withstand current와 혼동하지 않는다.",
    "tacit_knowledge": "보통 1s 또는 3s 기준 시간이 함께 따라오므로 시간 기준도 별도 저장하는 것이 바람직하다.",
    "output_format": "NUMBER",
    "required_yn": "Y",
    "multi_product_yn": "N",
    "active_yn": "Y",
    "updated_at": "2025-02-01 10:20:00",
    "author": "admin"
  },
  {
    "company_name": "HD현대일렉트릭",
    "company_code": "HDE",
    "dept_name": "전력기기 고압차단기설계",
    "dept_code": "C",
    "team_name": "고압차단기설계팀",
    "team_code": "C01",
    "classification_name": "설계 대상 유형",
    "classification_code": "SWITCHGEAR_TYPE",
    "classification_value_name": "High-Voltage AIS 170kV",
    "classification_value_code": "HV_AIS_170_KV",
    "field_name": "Rated Lightning Impulse Withstand Voltage",
    "field_code": "BIL",
    "description": "정격 뇌임펄스 내전압",
    "definition": "표준 뇌임펄스 파형에 대해 설비가 견딜 수 있는 정격 절연수준",
    "unit": "kV",
    "synonyms": "BIL, LIWV, lightning impulse withstand voltage",
    "priority_docs": "국제 표준 > 고객 사양문서 > 일반 사양문서",
    "extraction_rule": "switchgear type과 nominal voltage 조합이 AIS 170kV로 판별된 경우 우선 적용한다.",
    "exceptions": "power frequency withstand voltage와 구분한다.",
    "tacit_knowledge": "절연레벨은 표준 등급값으로 관리되므로 자유서술보다 표준값 매핑이 우선이다.",
    "output_format": "NUMBER",
    "required_yn": "Y",
    "multi_product_yn": "N",
    "active_yn": "Y",
    "updated_at": "2025-02-01 10:20:00",
    "author": "admin"
  }
]
[
  {
    "company_name": "HD현대일렉트릭",
    "company_code": "HDE",
    "dept_name": "전력기기 변압기설계",
    "dept_code": "D",
    "team_name": "변압기기본설계팀",
    "team_code": "D01",
    "classification_name": "설계 대상 유형",
    "classification_code": "PRODUCT_TYPE",
    "classification_value_name": "주변압기",
    "classification_value_code": "MAIN_TRANSFORMER",
    "field_name": "Rated Capacity",
    "field_code": "RATED_CAPACITY",
    "description": "변압기 정격 용량",
    "definition": "개별 변압기 제품에 대해 지정된 정격 용량",
    "unit": "MVA",
    "synonyms": "정격용량, transformer rating, rated capacity",
    "priority_docs": "고객 주문서 > 고객 사양문서 > 일반 사양문서",
    "extraction_rule": "프로젝트 문서에서 개별 제품 식별자(tag, equipment name, transformer no.)를 먼저 찾고, 해당 제품 문맥에서 정격 용량을 추출한다.",
    "exceptions": "프로젝트 총괄 용량과 개별 제품 용량을 혼동하지 않는다.",
    "tacit_knowledge": "TR-1, Main TR, GTU Transformer처럼 동일 제품의 다양한 호칭을 제품별로 클러스터링해야 한다.",
    "output_format": "NUMBER",
    "required_yn": "Y",
    "multi_product_yn": "Y",
    "active_yn": "Y",
    "updated_at": "2025-02-01 10:30:00",
    "author": "admin"
  },
  {
    "company_name": "HD현대일렉트릭",
    "company_code": "HDE",
    "dept_name": "전력기기 변압기설계",
    "dept_code": "D",
    "team_name": "변압기기본설계팀",
    "team_code": "D01",
    "classification_name": "설계 대상 유형",
    "classification_code": "PRODUCT_TYPE",
    "classification_value_name": "보조변압기",
    "classification_value_code": "AUX_TRANSFORMER",
    "field_name": "Vector Group",
    "field_code": "VECTOR_GROUP",
    "description": "변압기 결선군",
    "definition": "변압기 권선 결선 방식과 위상 변위를 나타내는 그룹",
    "unit": null,
    "synonyms": "결선군, vector group, winding connection",
    "priority_docs": "고객 사양문서 > 사내 설계 규정 > 일반 사양문서",
    "extraction_rule": "개별 보조변압기 제품 문맥에서 Dyn11, YNd1 등 표준 결선군 코드를 추출한다.",
    "exceptions": "주회로 결선 설명 문장과 결선군 코드를 혼동하지 않는다.",
    "tacit_knowledge": "결선군은 자유서술보다 IEC 표기 형식으로 정규화해야 후속 설계 자동화에 유리하다.",
    "output_format": "STRING",
    "required_yn": "N",
    "multi_product_yn": "Y",
    "active_yn": "Y",
    "updated_at": "2025-02-01 10:30:00",
    "author": "admin"
  }
]

### 결과 저장 테이블 project_extraction_result
| 컬럼                        | 설명               |
| ------------------------- | ---------------- |
| project_id                | 프로젝트 ID          |
| document_id               | 문서 ID            |
| dept_code                 | 부서코드             |
| product_key               | 제품 식별자, 다중 제품 대응 |
| classification_code       | 분류코드             |
| classification_value_code | 분류값코드            |
| field_code                | 필드코드             |
| extracted_value           | 추출값              |
| normalized_value          | 정규화값             |
| evidence_text             | 근거 문장            |
| source_document_type      | 근거 문서 유형         |
| confidence_score          | 신뢰도              |
| review_status             | 검토 상태            |
| extracted_at              | 추출일시             |
