from doc2spec.domain.extraction.models import ParsedDocument
from doc2spec.workflows.extraction.db_prompt_builder import DbPromptBuilder


def test_db_prompt_builder_preserves_structured_markdown_context() -> None:
    builder = DbPromptBuilder()

    context = builder.build_document_context(
        [
            ParsedDocument(
                source_file="sample.pdf",
                parse_method="docling_json",
                lossless_json={
                    "schema_name": "doc2spec.docling.lossless.v1",
                    "pages": [{"page_no": 1}],
                    "items": [
                        {
                            "item_type": "SectionHeaderItem",
                            "text": "Scope",
                            "page_no": 1,
                        },
                        {
                            "item_type": "TableItem",
                            "text": "Voltage 145 kV",
                            "page_no": 1,
                        },
                    ],
                    "text_content": "Scope\nVoltage 145 kV",
                },
                text_content="Scope\nVoltage 145 kV",
            )
        ]
    )

    assert "[문서명] sample.pdf" in context
    assert '"schema_name":"doc2spec.docling.lossless.v1"' in context
    assert '"item_type":"SectionHeaderItem"' in context
    assert '"text_content":"Scope\\nVoltage 145 kV"' in context
