
from fastapi.testclient import TestClient
import main


client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def create_document(tmp_path, monkeypatch, extension, content):
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)

    document_id = f"preview-test{extension}"
    stored_filename = f"{document_id}{extension}"
    file_path = tmp_path / stored_filename
    file_path.write_bytes(content)

    db = main.SessionLocal()

    try:
        document = main.models.Document(
            document_id=document_id,
            filename=f"sample{extension}",
            stored_filename=stored_filename,
            file_type=extension,
            file_size=len(content),
            status="uploaded",
        )

        db.add(document)
        db.commit()
    finally:
        db.close()

    return document_id, file_path


def remove_document(document_id):
    db = main.SessionLocal()

    try:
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


def test_preview_pdf_successfully(tmp_path, monkeypatch):
    document_id, file_path = create_document(
        tmp_path,
        monkeypatch,
        ".pdf",
        b"%PDF-1.4 test content",
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/preview"
        )

        assert response.status_code == 200
        assert response.headers["content-type"].startswith(
            "application/pdf"
        )
        assert "inline" in response.headers.get(
            "content-disposition", ""
        )
        assert response.content == file_path.read_bytes()
    finally:
        remove_document(document_id)


def test_preview_png_successfully(tmp_path, monkeypatch):
    document_id, file_path = create_document(
        tmp_path,
        monkeypatch,
        ".png",
        b"test png content",
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/preview"
        )

        assert response.status_code == 200
        assert response.headers["content-type"].startswith(
            "image/png"
        )
        assert response.content == file_path.read_bytes()
    finally:
        remove_document(document_id)


def test_preview_unsupported_csv_returns_415(
    tmp_path, monkeypatch
):
    document_id, _ = create_document(
        tmp_path,
        monkeypatch,
        ".csv",
        b"name,amount\nTest,100",
    )

    try:
        response = client.get(
            f"/api/documents/{document_id}/preview"
        )

        assert response.status_code == 415
        assert response.json()["detail"] == (
            "Preview is not supported for this file type."
        )
    finally:
        remove_document(document_id)


def test_preview_nonexistent_document_returns_404():
    response = client.get(
        "/api/documents/preview-document-does-not-exist/preview"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found."


def test_preview_missing_file_returns_404(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)

    document_id = "preview-missing-file-test"

    db = main.SessionLocal()

    try:
        document = main.models.Document(
            document_id=document_id,
            filename="missing.pdf",
            stored_filename="missing-preview-file.pdf",
            file_type=".pdf",
            file_size=100,
            status="uploaded",
        )

        db.add(document)
        db.commit()
    finally:
        db.close()

    try:
        response = client.get(
            f"/api/documents/{document_id}/preview"
        )

        assert response.status_code == 404
        assert response.json()["detail"] == (
            "The uploaded file could not be found on disk."
        )
    finally:
        remove_document(document_id)
