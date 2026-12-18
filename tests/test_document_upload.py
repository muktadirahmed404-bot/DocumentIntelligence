
import asyncio

from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

import main


client = TestClient(
    main.app,
    headers={"X-API-Key": "test-api-key"},
)


def upload_file(filename, content):
    return client.post(
        "/api/documents/upload",
        files=[
            (
                "files",
                (filename, content, "application/octet-stream"),
            )
        ],
    )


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


def test_upload_valid_pdf():
    content = b"%PDF-1.4\nSample PDF content"

    response = upload_file("test-upload.pdf", content)

    assert response.status_code == 200

    data = response.json()
    assert data["total_files"] == 1

    result = data["results"][0]

    assert result["status"] == "uploaded"
    assert result["filename"] == "test-upload.pdf"
    assert result["file_size"] == len(content)

    cleanup_document(result["document_id"])


def test_upload_empty_file_is_rejected():
    response = upload_file("empty.pdf", b"")

    assert response.status_code == 200

    result = response.json()["results"][0]

    assert result["status"] == "failed"
    assert result["error"] == "The uploaded file is empty."


def test_upload_unsupported_extension_is_rejected():
    response = upload_file("malware.exe", b"sample content")

    assert response.status_code == 200

    result = response.json()["results"][0]

    assert result["status"] == "failed"
    assert result["error"] == "Unsupported file type."


def test_upload_file_over_50_mb_is_rejected():
    oversized_content = b"x" * (main.MAX_FILE_SIZE + 1)

    response = upload_file("large.pdf", oversized_content)

    assert response.status_code == 200

    result = response.json()["results"][0]

    assert result["status"] == "failed"
    assert result["error"] == "File size exceeds the 50 MB limit."


def test_pdf_with_wrong_content_is_rejected():
    response = upload_file(
        "fake.pdf",
        b"This is not a PDF file",
    )

    assert response.status_code == 200

    result = response.json()["results"][0]

    assert result["status"] == "failed"
    assert result["error"] == (
        "File content does not match the "
        "file extension or the file format is invalid."
    )


def test_png_with_wrong_content_is_rejected():
    response = upload_file(
        "fake.png",
        b"This is not a PNG file",
    )

    assert response.status_code == 200

    result = response.json()["results"][0]

    assert result["status"] == "failed"
    assert result["error"] == (
        "File content does not match the "
        "file extension or the file format is invalid."
    )


def test_csv_with_binary_content_is_rejected():
    response = upload_file(
        "fake.csv",
        b"column1\x00column2",
    )

    assert response.status_code == 200

    result = response.json()["results"][0]

    assert result["status"] == "failed"
    assert result["error"] == (
        "File content does not match the "
        "file extension or the file format is invalid."
    )


def test_valid_csv_text_is_accepted():
    content = b"name,age\nRahim,22\n"

    response = upload_file("test.csv", content)

    assert response.status_code == 200

    result = response.json()["results"][0]

    assert result["status"] == "uploaded"
    assert result["filename"] == "test.csv"
    assert result["file_size"] == len(content)

    cleanup_document(result["document_id"])


def test_upload_more_than_maximum_file_count_is_rejected():
    files = [
        (
            "files",
            (
                f"test-{index}.pdf",
                b"%PDF-1.4\nTest",
                "application/pdf",
            ),
        )
        for index in range(main.MAX_UPLOAD_FILES + 1)
    ]

    response = client.post(
        "/api/documents/upload",
        files=files,
    )

    assert response.status_code == 413
    assert response.json()["detail"] == (
        "A maximum of 10 files can be uploaded per request."
    )


def test_upload_request_with_oversized_content_length_is_rejected():
    response = client.post(
        "/api/documents/upload",
        headers={
            "Content-Type": "multipart/form-data; boundary=test-boundary",
            "Content-Length": str(main.MAX_UPLOAD_REQUEST_SIZE + 1),
        },
        content=b"",
    )

    assert response.status_code == 413
    assert response.json()["detail"] == (
        "Upload request exceeds the size limit."
    )


def make_scope(headers=None):
    return {
        "type": "http",
        "method": "POST",
        "path": "/api/documents/upload",
        "headers": headers or [],
        "http_version": "1.1",
        "scheme": "http",
        "server": ("testserver", 80),
        "client": ("testclient", 12345),
        "query_string": b"",
        "root_path": "",
        "asgi": {"version": "3.0"},
    }


def make_receive(messages):
    async def receive():
        if messages:
            return messages.pop(0)

        return {"type": "http.disconnect"}

    return receive


def make_send(sent):
    async def send(message):
        sent.append(message)

    return send


def test_upload_request_without_content_length_exceeding_limit_is_rejected(
    monkeypatch,
):
    monkeypatch.setattr(main, "MAX_UPLOAD_REQUEST_SIZE", 8)

    messages = [
        {
            "type": "http.request",
            "body": b"12345",
            "more_body": True,
        },
        {
            "type": "http.request",
            "body": b"67890",
            "more_body": False,
        },
    ]

    async def downstream_app(scope, receive, send):
        while True:
            message = await receive()

            if message["type"] == "http.disconnect":
                return

            if not message.get("more_body", False):
                break

        response = JSONResponse(
            status_code=200,
            content={"detail": "Upload accepted"},
        )
        await response(scope, send)

    middleware = main.UploadRequestSizeLimitMiddleware(downstream_app)

    async def run_test():
        sent = []

        await middleware(
            make_scope(),
            make_receive(messages),
            make_send(sent),
        )

        return sent

    messages_sent = asyncio.run(run_test())

    response_start = next(
        message
        for message in messages_sent
        if message["type"] == "http.response.start"
    )

    assert response_start["status"] == 413


def test_upload_request_with_malformed_content_length_is_rejected():
    async def dummy_app(scope, receive, send):
        raise AssertionError(
            "Invalid Content-Length must be rejected before calling the app."
        )

    middleware = main.UploadRequestSizeLimitMiddleware(dummy_app)

    async def run_test():
        sent = []

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/documents/upload",
            "headers": [(b"content-length", b"invalid")],
        }

        async def receive():
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        await middleware(scope, receive, send)
        return sent

    sent = asyncio.run(run_test())

    response_start = next(
        message
        for message in sent
        if message["type"] == "http.response.start"
    )

    assert response_start["status"] == 400