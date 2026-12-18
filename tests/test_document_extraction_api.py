
from io import BytesIO
import json

import openpyxl
import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

import main


client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def make_pdf(text="Document Intelligence Test"):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), text)

    content = pdf.tobytes()
    pdf.close()

    return content


def make_excel():
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Cats"

    sheet.append(["Name", "Age"])
    sheet.append(["Milo", 2])

    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()

    return buffer.getvalue()


def make_png():
    buffer = BytesIO()

    Image.new("RGB", (200, 100), "white").save(
        buffer,
        format="PNG",
    )

    return buffer.getvalue()


def upload_file(filename, content):
    response = client.post(
        "/api/documents/upload",
        files=[
            (
                "files",
                (filename, content, "application/octet-stream"),
            )
        ],
    )

    assert response.status_code == 200

    result = response.json()["results"][0]
    assert result["status"] == "uploaded", result

    return result["document_id"]


def cleanup_document(document_id):
    db = main.SessionLocal()

    try:
        document = (
            db.query(main.models.Document)
            .filter_by(document_id=document_id)
            .first()
        )

        if document is not None:
            file_path = main.UPLOAD_DIR / document.stored_filename

            db.delete(document)
            db.commit()

            if file_path.exists():
                file_path.unlink()
    finally:
        db.close()


def test_pdf_extraction_api():
    document_id = upload_file(
        "api-test.pdf",
        make_pdf("Document Intelligence API Test"),
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract-pdf"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["document_id"] == document_id
        assert data["status"] == "extracted"
        assert "Document Intelligence API Test" in data["result"]["text"]

    finally:
        cleanup_document(document_id)


def test_csv_extraction_api():
    document_id = upload_file(
        "api-test.csv",
        b"Name,Age\nMilo,2\nLuna,3\n",
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract"
        )

        assert response.status_code == 200

        result = response.json()["result"]

        assert result["filename"].endswith(".csv")
        assert result["total_rows"] == 2
        assert result["columns"] == ["Name", "Age"]
        assert len(result["data"]) == 2

    finally:
        cleanup_document(document_id)


def test_excel_extraction_api():
    document_id = upload_file(
        "api-test.xlsx",
        make_excel(),
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract-excel"
        )

        assert response.status_code == 200

        result = response.json()["result"]

        assert result["filename"].endswith(".xlsx")
        assert result["total_sheets"] == 1
        assert "Cats" in result["sheets"]

        sheet = result["sheets"]["Cats"]

        assert sheet["columns"] == ["Name", "Age"]
        assert sheet["total_rows"] == 1

    finally:
        cleanup_document(document_id)


def test_image_extraction_api(monkeypatch):
    document_id = upload_file(
        "api-test.png",
        make_png(),
    )

    monkeypatch.setattr(
        main,
        "extract_image",
        lambda file_path: {
            "filename": "api-test.png",
            "text": "Invoice Number: INV-2026-001",
            "extraction_method": "ocr",
        },
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract-image"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["document_id"] == document_id
        assert data["status"] == "extracted"
        assert "INV-2026-001" in data["result"]["text"]

    finally:
        cleanup_document(document_id)


def test_invoice_extraction_api():
    pdf_content = make_pdf(
        "Invoice Number: INV-2026-001\n"
        "Supplier: ABC Technologies\n"
        "Date: 2026-12-17\n"
        "Total: 1000 BDT"
    )

    document_id = upload_file(
        "invoice-test.pdf",
        pdf_content,
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract-invoice"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["document_id"] == document_id
        assert data["status"] == "extracted"
        assert data["invoice"]["invoice_number"] == "INV-2026-001"
        assert data["invoice"]["supplier"] == "ABC Technologies"
        assert data["invoice"]["date"] == "2026-12-17"
        assert data["invoice"]["total"] is not None

    finally:
        cleanup_document(document_id)


def test_pdf_extraction_rejects_csv_file():
    document_id = upload_file(
        "wrong-type.csv",
        b"Name,Age\nMilo,2\n",
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract-pdf"
        )

        assert response.status_code == 400
        assert response.json()["detail"] == (
            "This endpoint supports PDF files only."
        )

    finally:
        cleanup_document(document_id)


def test_extraction_returns_404_for_unknown_document():
    response = client.get(
        "/api/documents/nonexistent-document-id/extract-pdf"
    )

    assert response.status_code == 404


def test_pdf_extraction_returns_422_when_extractor_reports_error(
    monkeypatch,
):
    document_id = upload_file(
        "corrupted-test.pdf",
        b"%PDF-1.4\nThis is intentionally corrupted PDF content.",
    )

    monkeypatch.setattr(
        main,
        "extract_pdf",
        lambda file_path: {"error": "Unable to read PDF."},
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract-pdf"
        )

        assert response.status_code == 422
        assert response.json()["detail"] == "Unable to read PDF."

    finally:
        cleanup_document(document_id)


def test_pdf_extraction_returns_404_when_file_is_missing():
    document_id = upload_file(
        "missing-file-test.pdf",
        make_pdf("Missing file test"),
    )

    db = main.SessionLocal()

    try:
        document = (
            db.query(main.models.Document)
            .filter_by(document_id=document_id)
            .first()
        )

        assert document is not None

        file_path = main.UPLOAD_DIR / document.stored_filename
        assert file_path.is_file()

        file_path.unlink()

    finally:
        db.close()

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract-pdf"
        )

        assert response.status_code == 404
        assert response.json()["detail"] == (
            "The uploaded file could not be found on disk."
        )

    finally:
        cleanup_document(document_id)


def test_pdf_extraction_returns_422_when_no_text_is_found():
    document_id = upload_file(
        "empty-text-test.pdf",
        make_pdf(""),
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/extract-pdf"
        )

        assert response.status_code == 422
        assert response.json()["detail"] == (
            "No text could be extracted from this PDF."
        )

    finally:
        cleanup_document(document_id)


def save_test_invoice_data(document_id, invoice):
    db = main.SessionLocal()

    try:
        document = (
            db.query(main.models.Document)
            .filter_by(document_id=document_id)
            .first()
        )

        assert document is not None

        document.invoice_data = json.dumps(invoice)
        db.commit()

    finally:
        db.close()


def test_invoice_extraction_detects_duplicate_invoice():
    existing_id = upload_file(
        "existing-invoice.pdf",
        make_pdf("Existing invoice document"),
    )

    current_id = upload_file(
        "current-invoice.pdf",
        make_pdf(
            "Invoice Number: INV-2026-001\n"
            "Supplier: ABC Technologies\n"
            "Date: 2026-12-17\n"
            "Total: 1000 BDT"
        ),
    )

    try:
        save_test_invoice_data(
            existing_id,
            {
                "invoice_number": "INV-2026-001",
                "supplier": "ABC Technologies",
            },
        )

        response = client.get(
            f"/api/documents/{current_id}/extract-invoice"
        )

        assert response.status_code == 200

        validation = response.json()["validation"]

        assert validation["is_valid"] is False
        assert validation["requires_manual_review"] is True
        assert any(
            "Potential duplicate invoice detected" in warning
            for warning in validation["warnings"]
        )

    finally:
        cleanup_document(current_id)
        cleanup_document(existing_id)


def test_same_invoice_number_with_different_supplier_is_not_duplicate():
    existing_id = upload_file(
        "different-supplier-invoice.pdf",
        make_pdf("Existing invoice document"),
    )

    current_id = upload_file(
        "current-invoice.pdf",
        make_pdf(
            "Invoice Number: INV-2026-001\n"
            "Supplier: ABC Technologies\n"
            "Date: 2026-12-17\n"
            "Total: 1000 BDT"
        ),
    )

    try:
        save_test_invoice_data(
            existing_id,
            {
                "invoice_number": "INV-2026-001",
                "supplier": "XYZ Solutions",
            },
        )

        response = client.get(
            f"/api/documents/{current_id}/extract-invoice"
        )

        assert response.status_code == 200

        validation = response.json()["validation"]

        assert not any(
            "Potential duplicate invoice detected" in warning
            for warning in validation["warnings"]
        )

    finally:
        cleanup_document(current_id)
        cleanup_document(existing_id)


def test_manual_invoice_correction_saves_corrected_data():
    document_id = upload_file(
        "manual-correction.pdf",
        make_pdf("Invoice correction test document"),
    )

    try:
        response = client.put(
            f"/api/documents/{document_id}/invoice",
            json={
                "invoice_number": "INV-CORRECTED-001",
                "supplier": "ABC Technologies",
                "date": "2026-12-17",
                "subtotal": 900,
                "tax": 100,
                "total": 1000,
                "currency": "BDT",
                "items": [],
            },
        )

        assert response.status_code == 200

        body = response.json()

        assert body["invoice"]["invoice_number"] == "INV-CORRECTED-001"
        assert body["invoice"]["supplier"] == "ABC Technologies"
        assert body["validation"]["is_valid"] is True
        assert body["message"] == "Invoice correction saved successfully."

        db = main.SessionLocal()

        try:
            document = (
                db.query(main.models.Document)
                .filter_by(document_id=document_id)
                .first()
            )

            assert document is not None

            saved_invoice = json.loads(document.invoice_data)

            assert saved_invoice["invoice_number"] == "INV-CORRECTED-001"
            assert saved_invoice["total"] == 1000

        finally:
            db.close()

    finally:
        cleanup_document(document_id)


def test_manual_invoice_correction_rejects_unknown_document():
    response = client.put(
        "/api/documents/unknown-document-id/invoice",
        json={
            "invoice_number": "INV-001",
            "supplier": "ABC Technologies",
            "date": "2026-12-17",
            "subtotal": 900,
            "tax": 100,
            "total": 1000,
            "currency": "BDT",
            "items": [],
        },
    )

    assert response.status_code == 404


def test_manual_invoice_correction_detects_invalid_total():
    document_id = upload_file(
        "invalid-correction.pdf",
        make_pdf("Invoice validation test document"),
    )

    try:
        response = client.put(
            f"/api/documents/{document_id}/invoice",
            json={
                "invoice_number": "INV-INVALID-001",
                "supplier": "ABC Technologies",
                "date": "2026-12-17",
                "subtotal": 900,
                "tax": 100,
                "total": 1200,
                "currency": "BDT",
                "items": [],
            },
        )

        assert response.status_code == 200

        validation = response.json()["validation"]

        assert validation["is_valid"] is False
        assert validation["requires_manual_review"] is True
        assert any(
            "does not match" in error
            for error in validation["errors"]
        )

    finally:
        cleanup_document(document_id)
