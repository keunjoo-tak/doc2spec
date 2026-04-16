from typing import Protocol


class CaseScheduler(Protocol):
    """케이스 작업 스케줄러 인터페이스."""

    def enqueue(self, case_id: str, queue_name: str) -> None:
        """작업을 큐에 적재한다."""


class InMemoryCaseScheduler:
    """초기 개발용 인메모리 스케줄러."""

    def __init__(self) -> None:
        self.enqueued_jobs: list[tuple[str, str]] = []

    def enqueue(self, case_id: str, queue_name: str) -> None:
        self.enqueued_jobs.append((case_id, queue_name))

