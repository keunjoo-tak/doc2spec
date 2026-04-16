from __future__ import annotations

from dataclasses import dataclass, field

from doc2spec.infra.document.structured_markdown import StructuredMarkdownFormatter


@dataclass
class _FakeSize:
    height: float


@dataclass
class _FakePage:
    size: _FakeSize


@dataclass
class _FakeBbox:
    left: float
    top: float
    right: float
    bottom: float

    def __getattr__(self, name: str) -> float:
        mapping = {
            "l": self.left,
            "t": self.top,
            "r": self.right,
            "b": self.bottom,
        }
        if name in mapping:
            return mapping[name]
        raise AttributeError(name)


@dataclass
class _FakeProv:
    page_no: int
    bbox: _FakeBbox


@dataclass
class _FakeCaption:
    text: str


@dataclass
class SectionHeaderItem:
    text: str
    prov: list[_FakeProv]


@dataclass
class TextItem:
    text: str
    prov: list[_FakeProv]


@dataclass
class TableData:
    grid: list[list[dict[str, object]]]


@dataclass
class TableItem:
    prov: list[_FakeProv]
    data: TableData
    captions: list[_FakeCaption] = field(default_factory=list)


class _FakeDocument:
    def __init__(self, items: list[tuple[object, int]]) -> None:
        self.pages = {
            1: _FakePage(size=_FakeSize(height=1000.0)),
            2: _FakePage(size=_FakeSize(height=1000.0)),
        }
        self._items = items

    def iterate_items(self, with_groups: bool = True):
        del with_groups
        yield from self._items


def _table_cell(
    text: str,
    *,
    row: int,
    col: int,
    column_header: bool = False,
) -> dict[str, object]:
    return {
        "text": text,
        "start_row_offset_idx": row,
        "start_col_offset_idx": col,
        "column_header": column_header,
    }


def test_structured_markdown_formatter_preserves_page_hierarchy_and_margin_text() -> None:
    formatter = StructuredMarkdownFormatter()
    document = _FakeDocument(
        [
                (
                    SectionHeaderItem(
                        text="Technical specification",
                        prov=[_FakeProv(page_no=1, bbox=_FakeBbox(left=10, top=960, right=200, bottom=930))],
                    ),
                    1,
                ),
                (
                    TextItem(
                        text="Confidential footer",
                        prov=[_FakeProv(page_no=1, bbox=_FakeBbox(left=10, top=40, right=200, bottom=10))],
                    ),
                    1,
                ),
                (
                    SectionHeaderItem(
                        text="Scope",
                        prov=[_FakeProv(page_no=1, bbox=_FakeBbox(left=10, top=780, right=200, bottom=750))],
                    ),
                    1,
                ),
                (
                    TextItem(
                        text="The switchgear shall comply with IEC standards.",
                        prov=[_FakeProv(page_no=1, bbox=_FakeBbox(left=10, top=720, right=400, bottom=690))],
                    ),
                    1,
                ),
                (
                    TableItem(
                        prov=[_FakeProv(page_no=1, bbox=_FakeBbox(left=10, top=650, right=400, bottom=500))],
                        captions=[_FakeCaption(text="Rated values")],
                        data=TableData(
                        grid=[
                            [
                                _table_cell("Parameter", row=0, col=0, column_header=True),
                                _table_cell("Value", row=0, col=1, column_header=True),
                            ],
                            [
                                _table_cell("Voltage", row=1, col=0),
                                _table_cell("145 kV", row=1, col=1),
                            ],
                        ]
                    ),
                ),
                1,
            ),
                (
                    SectionHeaderItem(
                        text="Technical specification",
                        prov=[_FakeProv(page_no=2, bbox=_FakeBbox(left=10, top=960, right=200, bottom=930))],
                    ),
                    1,
                ),
                (
                    TextItem(
                        text="Confidential footer",
                        prov=[_FakeProv(page_no=2, bbox=_FakeBbox(left=10, top=40, right=200, bottom=10))],
                    ),
                    1,
                ),
                (
                    TextItem(
                        text="Second page body text.",
                        prov=[_FakeProv(page_no=2, bbox=_FakeBbox(left=10, top=720, right=250, bottom=690))],
                    ),
                    1,
                ),
        ]
    )

    markdown = formatter.format_docling_document(document)

    assert "## Page 1" in markdown
    assert "## Page 2" in markdown
    assert "> Header: Technical specification" in markdown
    assert "> Footer: Confidential footer" in markdown
    assert "### Scope" in markdown
    assert "*Table: Rated values*" in markdown
    assert "|Parameter|Value|" in markdown
    assert "|Voltage|145 kV|" in markdown
    assert "Second page body text." in markdown


def test_structured_markdown_formatter_formats_ocr_pages_with_page_markers() -> None:
    formatter = StructuredMarkdownFormatter()

    markdown = formatter.format_ocr_pages(
        [
            "Repeated header\nPage 1\n\nBody line 1\nRepeated footer",
            "Repeated header\nPage 2\n\nBody line 2\nRepeated footer",
        ]
    )

    assert "## Page 1" in markdown
    assert "## Page 2" in markdown
    assert markdown.count("> Header: Repeated header") == 2
    assert markdown.count("> Footer: Repeated footer") == 2
    assert "Body line 1" in markdown
    assert "Body line 2" in markdown
