from pathlib import Path


class PromptLoader:
    """공통 응답 포맷 프롬프트 로더."""

    def __init__(self, prompt_path: str) -> None:
        self._prompt_path = Path(prompt_path)

    @property
    def prompt_path(self) -> Path:
        """프롬프트 파일 경로를 반환한다."""
        return self._prompt_path

    def load(self) -> str:
        """응답 포맷 프롬프트 파일 전체를 반환한다."""
        if not self._prompt_path.exists():
            raise FileNotFoundError(f"프롬프트 파일을 찾을 수 없다: {self._prompt_path}")
        return self._prompt_path.read_text(encoding="utf-8")
