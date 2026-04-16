# API 모듈

## 목적
외부 요청을 받아 검증하고, 도메인 및 workflow 계층으로 전달하는 FastAPI 진입 모듈이다.

## 공개 API
- `create_app`: 애플리케이션 팩토리
- `/health`
- `/api/v1/cases`

## 테스트 방법
```bash
pytest tests/unit
```

