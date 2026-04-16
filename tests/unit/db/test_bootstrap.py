from doc2spec.config.dependencies import get_session_factory
from doc2spec.infra.db.models import (
    ClassificationSchemaModel,
    FieldDefinitionModel,
    FieldPromptMetadataModel,
    OrgUnitModel,
    PromptTemplateModel,
)
from sqlalchemy import select


def test_bootstrap_inserts_org_units_and_rules() -> None:
    session_factory = get_session_factory()
    with session_factory() as session:
        org_count = len(session.scalars(select(OrgUnitModel)).all())
        schema_count = len(session.scalars(select(ClassificationSchemaModel)).all())
        field_count = len(session.scalars(select(FieldDefinitionModel)).all())
        prompt_count = len(session.scalars(select(PromptTemplateModel)).all())
        prompt_metadata_count = len(session.scalars(select(FieldPromptMetadataModel)).all())

    assert org_count >= 10
    assert schema_count >= 4
    assert field_count >= 8
    assert prompt_count >= 6
    assert prompt_metadata_count >= 10
