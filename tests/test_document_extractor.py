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



def test_extract_csv_rejects_more_than_row_limit(tmp_path, monkeypatch):
    file_path = tmp_path / "too-many.csv"
    file_path.write_text("Name\nMilo\nLuna\n", encoding="utf-8")
    monkeypatch.setattr(extractor, "MAX_CSV_ROWS", 1)
    result = extractor.extract_csv(str(file_path))
    assert "error" in result
    assert "row limit" in result["error"]


def test_extract_excel_rejects_large_uncompressed_archive(tmp_path, monkeypatch):
    import zipfile

    file_path = tmp_path / "large.xlsx"
    with zipfile.ZipFile(file_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "x" * 2_000)
        archive.writestr("xl/workbook.xml", "x")
        archive.writestr("xl/worksheets/sheet1.xml", "x")
    monkeypatch.setattr(extractor, "MAX_EXCEL_UNCOMPRESSED_BYTES", 100)
    result = extractor.extract_excel(str(file_path))
    assert result["error"] == "Unable to process this Excel file."


def test_extract_pdf_rejects_page_count_over_limit(tmp_path, monkeypatch):
    file_path = tmp_path / "too-many-pages.pdf"
    pdf = pymupdf.open()
    pdf.new_page()
    pdf.new_page()
    pdf.save(file_path)
    pdf.close()
    monkeypatch.setattr(extractor, "MAX_PDF_PAGES", 1)
    result = extractor.extract_pdf(str(file_path))
    assert result["error"] == "PDF exceeds the 1-page limit."


def test_extract_image_rejects_excessive_pixel_count(tmp_path, monkeypatch):
    file_path = tmp_path / "large.png"
    Image.new("RGB", (20, 20), "white").save(file_path)
    monkeypatch.setattr(extractor, "MAX_IMAGE_PIXELS", 100)
    result = extractor.extract_image(str(file_path))
    assert "error" in result
    assert "pixel limit" in result["error"]


def test_extract_image_does_not_expose_internal_exception(tmp_path):
    file_path = tmp_path / "broken.png"
    file_path.write_bytes(b"not an image")
    result = extractor.extract_image(str(file_path))
    assert result["error"] == "Unable to process this image file."
    assert "cannot identify image file" not in result["error"]
