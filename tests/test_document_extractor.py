import openpyxl
import pymupdf
from PIL import Image

from app.services import document_extractor as extractor


def test_extract_csv_reads_rows_and_columns(tmp_path):
    file_path = tmp_path / "cats.csv"
    file_path.write_text(
        "Name,Age\nMilo,2\nLuna,3\n",
        encoding="utf-8",
    )

    result = extractor.extract_csv(str(file_path))

    assert result["filename"] == "cats.csv"
    assert result["total_rows"] == 2
    assert result["columns"] == ["Name", "Age"]
    assert len(result["data"]) == 2


def test_extract_excel_reads_worksheet(tmp_path):
    file_path = tmp_path / "cats.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Cats"
    sheet.append(["Name", "Age"])
    sheet.append(["Milo", "2"])
    workbook.save(file_path)
    workbook.close()

    result = extractor.extract_excel(str(file_path))

    assert result["filename"] == "cats.xlsx"
    assert result["total_sheets"] == 1
    assert "Cats" in result["sheets"]
    assert result["sheets"]["Cats"]["columns"] == ["Name", "Age"]
    assert result["sheets"]["Cats"]["total_rows"] == 1


def test_extract_pdf_reads_selectable_text(tmp_path):
    file_path = tmp_path / "sample.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Document Intelligence Test")
    pdf.save(file_path)
    pdf.close()

    result = extractor.extract_pdf(str(file_path))

    assert result["filename"] == "sample.pdf"
    assert result["total_pages"] == 1
    assert "Document Intelligence Test" in result["text"]
    assert result["pages"][0]["extraction_method"] != "ocr"


def test_extract_image_runs_ocr(tmp_path, monkeypatch):
    file_path = tmp_path / "sample.png"
    Image.new("RGB", (200, 100), "white").save(file_path)

    monkeypatch.setattr(
        extractor.pytesseract,
        "image_to_string",
        lambda image, lang="eng": "Invoice Number INV-2026-001",
    )

    result = extractor.extract_image(str(file_path))

    assert result["filename"] == "sample.png"
    assert result["image_format"] == "PNG"
    assert result["width"] == 200
    assert result["height"] == 100
    assert "INV-2026-001" in result["text"]
    assert result["extraction_method"] == "ocr"


def test_extract_invoice_fields_extracts_invoice_number():
    text = """
    Invoice Number: INV-2026-001
    Supplier: ABC Technologies
    Date: 2026-12-17
    Total: 1000 BDT
    """

    result = extractor.extract_invoice_fields(text)

    assert result["invoice_number"] == "INV-2026-001"
    assert result["supplier"] == "ABC Technologies"
    assert result["date"] == "2026-12-17"
    assert result["total"] is not None
