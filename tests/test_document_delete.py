
from pathlib import Path

from fastapi.testclient import TestClient

import main


client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def create_test_document(db, document_id, filename="delete_test.pdf"):
    stored_filename = f"{document_id}.pdf"
    file_path = main.UPLOAD_DIR / stored_filename

    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(b"%PDF-1.4 test content")

    document = main.models.Document(
        document_id=document_id,
        filename=filename,
        stored_filename=stored_filename,
        file_type=".pdf",
        file_size=file_path.stat().st_size,
        status="uploaded",
    )

    db.add(document)
    db.commit()

    return file_path


def test_delete_document_removes_record_and_file():
    document_id = "test-delete-document-001"
    db = main.SessionLocal()

    try:
        file_path = create_test_document(db, document_id)

        response = client.delete(
            f"/api/documents/{document_id}"
        )

        assert response.status_code == 200
        assert response.json()["document_id"] == document_id
        assert response.json()["file_deleted"] is True
        assert not file_path.exists()

        document = (
            db.query(main.models.Document)
            .filter_by(document_id=document_id)
            .first()
        )

        assert document is None

    finally:
        db.rollback()

        db.query(main.models.Document).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)

        db.commit()

        possible_file = main.UPLOAD_DIR / f"{document_id}.pdf"

        if possible_file.exists():
            possible_file.unlink()

        db.close()


def test_delete_nonexistent_document_returns_404():
    response = client.delete(
        "/api/documents/nonexistent-delete-document-987"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found."


def test_delete_document_when_file_is_missing():
    document_id = "test-delete-missing-file-001"
    db = main.SessionLocal()

    try:
        document = main.models.Document(
            document_id=document_id,
            filename="missing_file.pdf",
            stored_filename=f"{document_id}.pdf",
            file_type=".pdf",
            file_size=100,
            status="uploaded",
        )

        db.add(document)
        db.commit()

        file_path = main.UPLOAD_DIR / f"{document_id}.pdf"

        if file_path.exists():
            file_path.unlink()

        response = client.delete(
            f"/api/documents/{document_id}"
        )

        assert response.status_code == 200
        assert response.json()["file_deleted"] is True

        remaining_document = (
            db.query(main.models.Document)
            .filter_by(document_id=document_id)
            .first()
        )

        assert remaining_document is None

    finally:
        db.rollback()

        db.query(main.models.Document).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)

        db.commit()

        possible_file = main.UPLOAD_DIR / f"{document_id}.pdf"

        if possible_file.exists():
            possible_file.unlink()

        db.close()
