from __future__ import annotations

import io
from types import SimpleNamespace

import openpyxl
import pytest
from pypdf import PdfWriter

from agentsorch.knowledge.repository import document_extractors
from agentsorch.knowledge.repository.document_extractors import (
    DocumentExtractionError,
    DocumentExtractorUnavailable,
    PdfDocumentExtractor,
    XlsxDocumentExtractor,
)


def test_pdf_extractor_preserves_page_provenance(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakePage:
        images: tuple[object, ...] = ()

        def __init__(self, text: str) -> None:
            self.text = text

        def extract_text(self) -> str:
            return self.text

    class FakeReader:
        is_encrypted = False

        def __init__(self, _stream: object, *, strict: bool) -> None:
            assert strict is False
            self.pages = [
                FakePage("Architecture\nService A\n"),
                FakePage("\n"),
                FakePage("API B"),
            ]

    monkeypatch.setattr(
        document_extractors,
        "import_module",
        lambda name: SimpleNamespace(PdfReader=FakeReader) if name == "pypdf" else None,
    )

    units = PdfDocumentExtractor().extract(
        b"not-a-real-pdf",
        path="docs/architecture.pdf",
    )

    assert tuple(item.discriminator for item in units) == ("pdf:page:1", "pdf:page:3")
    assert units[0].content == "Architecture\nService A"
    assert units[0].section_kind == "pdf-page"
    assert units[0].locator == {"format": "pdf", "page": 1, "page_count": 3}
    assert units[1].locator["page"] == 3


def test_pdf_extractor_fails_closed_for_image_only_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ImageOnlyPage:
        images = (object(),)

        def extract_text(self) -> str:
            return ""

    class FakeReader:
        is_encrypted = False
        pages = (ImageOnlyPage(),)

        def __init__(self, _stream: object, *, strict: bool) -> None:
            assert strict is False

    monkeypatch.setattr(
        document_extractors,
        "import_module",
        lambda name: SimpleNamespace(PdfReader=FakeReader) if name == "pypdf" else None,
    )

    with pytest.raises(DocumentExtractionError) as captured:
        PdfDocumentExtractor().extract(b"pdf", path="docs/scanned.pdf")

    assert captured.value.category == "non_text_pdf_page"


def test_pdf_extractor_fails_closed_for_encrypted_documents() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.encrypt("secret")
    buffer = io.BytesIO()
    writer.write(buffer)

    with pytest.raises(DocumentExtractionError) as captured:
        PdfDocumentExtractor().extract(buffer.getvalue(), path="docs/private.pdf")

    assert captured.value.category == "encrypted_document"


def test_pdf_extractor_reports_optional_dependency_unavailability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(name: str) -> object:
        if name == "pypdf":
            raise ImportError(name)
        raise AssertionError(name)

    monkeypatch.setattr(document_extractors, "import_module", unavailable)

    with pytest.raises(DocumentExtractorUnavailable) as captured:
        PdfDocumentExtractor().extract(b"pdf", path="docs/architecture.pdf")

    assert captured.value.category == "extractor_unavailable"
    assert captured.value.package == "pypdf"


def test_xlsx_extractor_preserves_sheet_range_coordinates_and_formulas() -> None:
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = "Offer Structure"
    worksheet["A1"] = "field"
    worksheet["B1"] = "type"
    worksheet["C1"] = "required"
    worksheet["A2"] = "userRoles"
    worksheet["B2"] = "string"
    worksheet["C2"] = True
    worksheet["A3"] = "computed"
    worksheet["B3"] = "=A2&B2"
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()

    units = XlsxDocumentExtractor().extract(
        buffer.getvalue(),
        path="business/offer-structure.xlsx",
    )

    assert len(units) == 1
    unit = units[0]
    assert unit.section_kind == "xlsx-worksheet-range"
    assert unit.section_name == "'Offer Structure'!A1:C3"
    assert unit.locator == {
        "format": "xlsx",
        "sheet": "Offer Structure",
        "range": "A1:C3",
        "row_start": 1,
        "row_end": 3,
        "cell_count": 8,
    }
    assert "A2=userRoles" in unit.content
    assert "C2=true" in unit.content
    assert "B3==A2&B2" in unit.content


def test_xlsx_extractor_is_deterministic_for_row_grouping() -> None:
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = "Mapping"
    for row in range(1, 83):
        worksheet.cell(row=row, column=1, value=f"field-{row}")
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()

    extractor = XlsxDocumentExtractor()
    first = extractor.extract(buffer.getvalue(), path="mapping.xlsx")
    second = extractor.extract(buffer.getvalue(), path="mapping.xlsx")

    assert first == second
    assert tuple(item.locator["range"] for item in first) == ("A1:A80", "A81:A82")
