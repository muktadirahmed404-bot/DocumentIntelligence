
from fastapi.testclient import TestClient

import main

client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def create_test_document(
    document_id,
    extracted_text="Sample extracted text",
    invoice_data=None,
):
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)

        document = main.models.Document(
            document_id=document_id,
            filename="details_invoice.pdf",
            stored_filename=f"{document_id}.pdf",
            file_type=".pdf",
            file_size=2048,
            status="extracted",
            extracted_text=extracted_text,
            invoice_data=invoice_data,
        )

        db.add(document)
        db.commit()
    finally:
        db.close()


def delete_test_document(document_id):
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_get_existing_document_details():
    document_id = "test-details-document-001"

    create_test_document(
        document_id,
        extracted_text="Supplier: ABC Technologies\nTotal: 1000 BDT",
        invoice_data=(
            '{"invoice_number":"INV-001",'
            '"supplier":"ABC Technologies",'
            '"total":1000,"currency":"BDT"}'
        ),
    )

    try:
        response = client.get(f"/api/documents/{document_id}")

        assert response.status_code == 200

        data = response.json()
        assert data["document_id"] == document_id
        assert data["filename"] == "details_invoice.pdf"
        assert data["status"] == "extracted"
        assert "ABC Technologies" in data["extracted_text"]
        assert data["invoice"]["supplier"] == "ABC Technologies"
    finally:
        delete_test_document(document_id)


def test_get_nonexistent_document_returns_404():
    response = client.get(
        "/api/documents/nonexistent-document-12345"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found."


def test_document_details_without_invoice_data():
    document_id = "test-details-no-invoice"

    create_test_document(document_id)

    try:
        response = client.get(f"/api/documents/{document_id}")

        assert response.status_code == 200
        assert response.json()["invoice"] is None
    finally:
        delete_test_document(document_id)


def test_document_details_without_extracted_text():
    document_id = "test-details-no-text"

    create_test_document(
        document_id,
        extracted_text=None,
    )

    try:
        response = client.get(f"/api/documents/{document_id}")

        assert response.status_code == 200
        assert response.json()["extracted_text"] is None
    finally:
        delete_test_document(document_id)


def test_document_details_with_invalid_invoice_json():
    document_id = "test-details-invalid-invoice"

    create_test_document(
        document_id,
        invoice_data="{invalid json",
    )

    try:
        response = client.get(f"/api/documents/{document_id}")

        assert response.status_code == 200
        assert response.json()["invoice"] is None
    finally:
        delete_test_document(document_id)


def test_document_details_returns_file_metadata():
    document_id = "test-details-metadata"

    create_test_document(document_id)

    try:
        response = client.get(f"/api/documents/{document_id}")

        assert response.status_code == 200

        data = response.json()
        assert data["stored_filename"] == f"{document_id}.pdf"
        assert data["file_type"] == ".pdf"
        assert data["file_size"] == 2048
        assert data["uploaded_at"] is not None
    finally:
        delete_test_document(document_id)
