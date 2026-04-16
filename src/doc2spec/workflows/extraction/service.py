from doc2spec.domain.cases.models import AcceptedTask, CaseRecord
from doc2spec.infra.queue.scheduler import CaseScheduler


class ExtractionOrchestrator:
    """파일 단위와 필드 단위 병렬 실행 계획을 생성한다."""

    def __init__(self, scheduler: CaseScheduler) -> None:
        self._scheduler = scheduler

    def plan_initial_tasks(self, case_record: CaseRecord) -> list[AcceptedTask]:
        tasks = [
            AcceptedTask(queue_name="normalization", task_name="normalize_documents"),
            AcceptedTask(queue_name="extraction", task_name="extract_fields"),
        ]
        for task in tasks:
            self._scheduler.enqueue(case_id=case_record.case_id, queue_name=task.queue_name)
        return tasks

