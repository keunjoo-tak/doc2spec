from docling.document_converter import DocumentConverter

from doc2spec.infra.document.docling_parser import DoclingParser


def test_docling_parser_builds_converter_from_local_artifacts() -> None:
    parser = DoclingParser("/home/a524405/models/docling")

    converter = parser.get_converter()

    assert isinstance(converter, DocumentConverter)

