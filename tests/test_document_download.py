
import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient

import main


client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def create_document(filename, stored_filename, content):
    document_id = str(uuid.uuid4())

    db = main.SessionLocal()

    try:
        document = main.models.Document(
            document_id=document_id,
            filename=filename,
            stored_filename=stored_filename,
            file_type=".pdf",
            file_size=len(content),
            status="uploaded",
            uploaded_at=datetime.now(timezone.utc),
        )

        db.add(document)
        db.commit()

        return document_id

    finally:
        db.close()


def test_download_document_successfully():
    document_id = str(uuid.uuid4())
    filename = "download_test.pdf"
    stored_filename = f"{document_id}.pdf"
    content = b"%PDF-1.4 test document content"

    main.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    file_path = main.UPLOAD_DIR / stored_filename
    file_path.write_bytes(content)

    created_id = None

    try:
        created_id = create_document(
            filename,
            stored_filename,
            content,
        )

        response = client.get(
            f"/api/documents/{created_id}/download"
        )

        assert response.status_code == 200
        assert response.content == content
        assert "attachment" in response.headers["content-disposition"]
        assert filename in response.headers["content-disposition"]

    finally:
        db = main.SessionLocal()

        try:
            if created_id:
                db.query(main.models.Document).filter_by(
                    document_id=created_id
                ).delete()
                db.commit()
        finally:
            db.close()
            file_path.unlink(missing_ok=True)


def test_download_nonexistent_document_returns_404():
    response = client.get(
        f"/api/documents/{uuid.uuid4()}/download"
    )

    assert response.status_code == 404


def test_download_document_when_file_is_missing_returns_404():
    document_id = str(uuid.uuid4())
    stored_filename = f"{document_id}.pdf"
    created_id = None

    try:
        created_id = create_document(
            "missing_file.pdf",
            stored_filename,
            b"placeholder",
        )

        response = client.get(
            f"/api/documents/{created_id}/download"
        )

        assert response.status_code == 404

    finally:
        db = main.SessionLocal()

        try:
            if created_id:
                db.query(main.models.Document).filter_by(
                    document_id=created_id
                ).delete()
                db.commit()
        finally:
            db.close()
