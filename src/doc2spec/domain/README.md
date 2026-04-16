# domain 모듈

## 목적
케이스, 추출 정책, 응답 계약 등 시스템의 핵심 도메인 모델을 정의한다.

## 공개 API
- `CaseRecord`, `CaseSubmissionResponse`
- `ExtractionPolicy`, `ExtractionField`
- 정책 저장소 인터페이스

## 테스트 방법
```bash
pytest tests/unit
```

