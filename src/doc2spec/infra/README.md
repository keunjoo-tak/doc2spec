# infra 모듈

## 목적
스토리지, 큐, 모델 추론 같은 외부 의존성 어댑터를 정의한다.

## 공개 API
- `CaseRepository`
- `RuleRepository`
- `ResultRepository`
- `InMemoryCaseScheduler`
- `LLMClient`

## 테스트 방법
```bash
pytest tests/unit
```
