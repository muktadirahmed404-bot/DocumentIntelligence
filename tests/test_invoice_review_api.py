
import json
import uuid

from fastapi.testclient import TestClient

import main


client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def create_document_with_invoice(invoice_data=None):
    db = main.SessionLocal()

    try:
        document = main.models.Document(
            document_id=uuid.uuid4().hex,
            filename="review-test.pdf",
            stored_filename="review-test.pdf",
            file_type=".pdf",
            file_size=100,
            status="extracted",
            extracted_text="Invoice review test",
            invoice_data=(
                json.dumps(invoice_data, ensure_ascii=False)
                if invoice_data is not None
                else None
            ),
        )

        db.add(document)
        db.commit()

        return document.document_id

    finally:
        db.close()


def cleanup_document(document_id):
    db = main.SessionLocal()

    try:
        db.query(
            main.models.InvoiceCorrectionHistory
        ).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)

        db.query(
            main.models.InvoiceReview
        ).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)

        document = (
            db.query(main.models.Document)
            .filter_by(document_id=document_id)
            .first()
        )

        if document is not None:
            db.delete(document)

        db.commit()

    finally:
        db.close()


def test_invoice_review_returns_invoice_and_status():
    invoice = {
        "invoice_number": "REV-001",
        "supplier": "ABC Technologies",
        "date": "2026-12-17",
        "subtotal": 900,
        "tax": 100,
        "total": 1000,
        "currency": "BDT",
    }

    document_id = create_document_with_invoice(invoice)

    try:
        response = client.get(
            f"/api/documents/{document_id}/invoice/review"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["document_id"] == document_id
        assert data["invoice"] == invoice
        assert data["review_status"] == "Pending Review"
        assert "validation" in data

    finally:
        cleanup_document(document_id)


def test_invoice_review_returns_404_without_invoice_data():
    document_id = create_document_with_invoice()

    try:
        response = client.get(
            f"/api/documents/{document_id}/invoice/review"
        )

        assert response.status_code == 404

    finally:
        cleanup_document(document_id)


def test_invoice_review_returns_404_for_unknown_document():
    response = client.get(
        "/api/documents/unknown-review-document/invoice/review"
    )

    assert response.status_code == 404


def test_invoice_history_returns_empty_list_initially():
    invoice = {
        "invoice_number": "REV-002",
        "supplier": "ABC Technologies",
        "date": "2026-12-17",
        "subtotal": 900,
        "tax": 100,
        "total": 1000,
        "currency": "BDT",
    }

    document_id = create_document_with_invoice(invoice)

    try:
        response = client.get(
            f"/api/documents/{document_id}/invoice/history"
        )

        assert response.status_code == 200

        data = response.json()

        assert data["document_id"] == document_id
        assert data["history"] == []

    finally:
        cleanup_document(document_id)


def test_invoice_history_returns_404_for_unknown_document():
    response = client.get(
        "/api/documents/unknown-history-document/invoice/history"
    )

    assert response.status_code == 404


def test_invoice_correction_saves_data_and_review_status():
    original_invoice = {
        "invoice_number": "REV-003",
        "supplier": "ABC Technologies",
        "date": "2026-12-17",
        "subtotal": 900,
        "tax": 100,
        "total": 1000,
        "currency": "BDT",
        "items": [],
    }

    corrected_invoice = {
        "invoice_number": "REV-003",
        "supplier": "ABC Technologies Ltd",
        "date": "2026-12-17",
        "subtotal": 900,
        "tax": 100,
        "total": 1000,
        "currency": "BDT",
        "items": [],
    }

    document_id = create_document_with_invoice(original_invoice)

    try:
        response = client.put(
            f"/api/documents/{document_id}/invoice",
            json=corrected_invoice,
        )

        assert response.status_code == 200, response.text

        data = response.json()

        assert data["invoice"]["supplier"] == "ABC Technologies Ltd"
        assert data["status"] == "extracted"
        assert data["review_status"] in (
            "Validated",
            "Needs Correction",
        )
        assert "supplier" in data["changed_fields"]

        review_response = client.get(
            f"/api/documents/{document_id}/invoice/review"
        )

        assert review_response.status_code == 200

        review_data = review_response.json()

        assert (
            review_data["invoice"]["supplier"]
            == "ABC Technologies Ltd"
        )
        assert (
            review_data["review_status"]
            == data["review_status"]
        )

    finally:
        cleanup_document(document_id)


def test_invoice_correction_creates_history():
    original_invoice = {
        "invoice_number": "REV-004",
        "supplier": "Old Supplier",
        "date": "2026-12-17",
        "subtotal": 900,
        "tax": 100,
        "total": 1000,
        "currency": "BDT",
        "items": [],
    }

    corrected_invoice = {
        "invoice_number": "REV-004",
        "supplier": "New Supplier",
        "date": "2026-12-17",
        "subtotal": 900,
        "tax": 100,
        "total": 1000,
        "currency": "BDT",
        "items": [],
    }

    document_id = create_document_with_invoice(original_invoice)

    try:
        response = client.put(
            f"/api/documents/{document_id}/invoice",
            json=corrected_invoice,
        )

        assert response.status_code == 200, response.text

        history_response = client.get(
            f"/api/documents/{document_id}/invoice/history"
        )

        assert history_response.status_code == 200

        history = history_response.json()["history"]

        assert len(history) == 1
        assert (
            history[0]["old_invoice"]["supplier"]
            == "Old Supplier"
        )
        assert (
            history[0]["new_invoice"]["supplier"]
            == "New Supplier"
        )
        assert "supplier" in history[0]["changed_fields"]
        assert history[0]["changed_by"] == "system"

    finally:
        cleanup_document(document_id)


def test_unchanged_invoice_does_not_create_duplicate_history():
    invoice = {
        "invoice_number": "REV-005",
        "supplier": "ABC Technologies",
        "date": "2026-12-17",
        "subtotal": 900,
        "tax": 100,
        "total": 1000,
        "currency": "BDT",
        "items": [],
    }

    document_id = create_document_with_invoice(invoice)

    try:
        response = client.put(
            f"/api/documents/{document_id}/invoice",
            json=invoice,
        )

        assert response.status_code == 200, response.text
        assert response.json()["changed_fields"] == []

        history_response = client.get(
            f"/api/documents/{document_id}/invoice/history"
        )

        assert history_response.status_code == 200
        assert history_response.json()["history"] == []

    finally:
        cleanup_document(document_id)
