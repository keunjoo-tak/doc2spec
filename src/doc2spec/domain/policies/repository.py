from typing import Protocol

from doc2spec.domain.policies.models import ExtractionField, ExtractionPolicy, TacitKnowledge


class ExtractionPolicyRepository(Protocol):
    """추출 정책 조회 인터페이스."""

    def get_by_organization(self, company: str, department: str, team: str) -> ExtractionPolicy:
        """조직 키에 해당하는 정책을 반환한다."""


class InMemoryExtractionPolicyRepository:
    """초기 개발용 인메모리 정책 저장소."""

    def get_by_organization(self, company: str, department: str, team: str) -> ExtractionPolicy:
        return ExtractionPolicy(
            policy_id=f"{company}-{department}-{team}".lower(),
            version="2026.04.v1",
            company=company,
            department=department,
            team=team,
            fields=[
                ExtractionField(
                    key="rated_voltage",
                    display_name="정격 전압",
                    value_format="number",
                    unit="V",
                    synonyms=["voltage", "rated voltage"],
                ),
                ExtractionField(
                    key="rated_current",
                    display_name="정격 전류",
                    value_format="number",
                    unit="A",
                    synonyms=["current", "rated current"],
                ),
            ],
            tacit_knowledge=[
                TacitKnowledge(
                    title="표 우선 원칙",
                    description="동일 값이 본문과 표에 동시에 있으면 표 값을 우선 증거로 사용한다.",
                )
            ],
            output_schema_name="default_spec_v1",
        )

