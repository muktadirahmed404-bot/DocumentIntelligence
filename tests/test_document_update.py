from fastapi.testclient import TestClient

import main

client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def create_document(document_id: str):
    db = main.SessionLocal()
    try:
        document = main.models.Document(
            document_id=document_id,
            filename="original.pdf",
            stored_filename="stored_original.pdf",
            file_type=".pdf",
            file_size=1024,
            status="extracted",
            extracted_text="Original extracted text",
            invoice_data='{"total": 500}',
        )
        db.add(document)
        db.commit()
    finally:
        db.close()


def get_document_from_db(document_id: str):
    db = main.SessionLocal()
    try:
        document = (
            db.query(main.models.Document)
            .filter_by(document_id=document_id)
            .first()
        )

        if document is None:
            return None

        return {
            "filename": document.filename,
            "stored_filename": document.stored_filename,
            "file_type": document.file_type,
            "file_size": document.file_size,
            "extracted_text": document.extracted_text,
            "invoice_data": document.invoice_data,
        }
    finally:
        db.close()


def delete_test_document(document_id: str):
    db = main.SessionLocal()
    try:
        db.query(main.models.Document).filter_by(
            document_id=document_id
        ).delete()
        db.commit()
    finally:
        db.close()


def test_update_document_filename_successfully():
    document_id = "test-update-success-001"
    create_document(document_id)

    try:
        response = client.patch(
            f"/api/documents/{document_id}",
            json={"filename": "updated.pdf"},
        )

        assert response.status_code == 200

        body = response.json()
        assert body["message"] == "Document filename updated successfully."
        assert body["document"]["filename"] == "updated.pdf"

        saved = get_document_from_db(document_id)

        assert saved is not None
        assert saved["filename"] == "updated.pdf"
        assert saved["stored_filename"] == "stored_original.pdf"
        assert saved["file_type"] == ".pdf"
        assert saved["file_size"] == 1024
        assert saved["extracted_text"] == "Original extracted text"
        assert saved["invoice_data"] == '{"total": 500}'

    finally:
        delete_test_document(document_id)


def test_update_document_returns_404_for_missing_document():
    response = client.patch(
        "/api/documents/nonexistent-update-document",
        json={"filename": "updated.pdf"},
    )

    assert response.status_code == 404


def test_update_document_rejects_empty_filename():
    document_id = "test-update-empty-001"
    create_document(document_id)

    try:
        response = client.patch(
            f"/api/documents/{document_id}",
            json={"filename": "   "},
        )

        assert response.status_code == 422

        saved = get_document_from_db(document_id)
        assert saved["filename"] == "original.pdf"

    finally:
        delete_test_document(document_id)


def test_update_document_rejects_directory_path():
    document_id = "test-update-path-001"
    create_document(document_id)

    try:
        response = client.patch(
            f"/api/documents/{document_id}",
            json={"filename": "folder/updated.pdf"},
        )

        assert response.status_code == 422

        saved = get_document_from_db(document_id)
        assert saved["filename"] == "original.pdf"

    finally:
        delete_test_document(document_id)


def test_update_document_rejects_mismatched_extension():
    document_id = "test-update-extension-001"
    create_document(document_id)

    try:
        response = client.patch(
            f"/api/documents/{document_id}",
            json={"filename": "updated.csv"},
        )

        assert response.status_code == 422

        saved = get_document_from_db(document_id)
        assert saved["filename"] == "original.pdf"

    finally:
        delete_test_document(document_id)


def test_update_document_does_not_change_another_document():
    first_id = "test-update-first-001"
    second_id = "test-update-second-001"

    create_document(first_id)
    create_document(second_id)

    try:
        response = client.patch(
            f"/api/documents/{first_id}",
            json={"filename": "first-updated.pdf"},
        )

        assert response.status_code == 200

        first_document = get_document_from_db(first_id)
        second_document = get_document_from_db(second_id)

        assert first_document["filename"] == "first-updated.pdf"
        assert second_document["filename"] == "original.pdf"

    finally:
        delete_test_document(first_id)
        delete_test_document(second_id)