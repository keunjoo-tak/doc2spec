from typing import Protocol

from doc2spec.domain.cases.models import CaseRecord


class CaseStore(Protocol):
    """케이스 저장소 인터페이스."""

    def save(self, case_record: CaseRecord) -> None:
        """케이스를 저장한다."""


class InMemoryCaseStore:
    """초기 개발용 인메모리 저장소."""

    def __init__(self) -> None:
        self._records: dict[str, CaseRecord] = {}

    def save(self, case_record: CaseRecord) -> None:
        self._records[case_record.case_id] = case_record

