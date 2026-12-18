
import uuid

from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


def unique_email():
    return f"auth-test-{uuid.uuid4().hex}@example.com"


def register_user(email, password="StrongPass123"):
    return client.post(
        "/api/auth/register",
        json={"email": email, "password": password},
    )


def login_user(email, password="StrongPass123"):
    return client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )


def test_register_and_login_returns_bearer_token():
    email = unique_email()

    register_response = register_user(email)
    assert register_response.status_code == 201

    login_response = login_user(email)
    assert login_response.status_code == 200

    data = login_response.json()
    assert data["token_type"].lower() == "bearer"
    assert data["access_token"]


def test_login_rejects_wrong_password():
    email = unique_email()

    assert register_user(email).status_code == 201

    response = login_user(email, "WrongPassword123")

    assert response.status_code == 401


def test_users_cannot_access_each_others_documents():
    email_a = unique_email()
    email_b = unique_email()

    assert register_user(email_a).status_code == 201
    assert register_user(email_b).status_code == 201

    login_a = login_user(email_a)
    login_b = login_user(email_b)

    assert login_a.status_code == 200
    assert login_b.status_code == 200

    token_a = login_a.json()["access_token"]
    token_b = login_b.json()["access_token"]

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    upload_response = client.post(
        "/api/documents/upload",
        headers=headers_a,
        files={
            "files": (
                "ownership-test.csv",
                b"name,amount\nTest,100\n",
                "text/csv",
            )
        },
    )

    assert upload_response.status_code in (200, 201), (
        f"Upload failed: {upload_response.status_code} "
        f"{upload_response.text}"
    )

    # Confirm that user B cannot list user A's documents.
    list_response = client.get(
        "/api/documents",
        headers=headers_b,
    )
    assert list_response.status_code == 200

    list_data = list_response.json()
    assert "ownership-test.csv" not in str(list_data)

    # The uploaded document ID is obtained from user A's document list.
    owner_list = client.get(
        "/api/documents",
        headers=headers_a,
    )
    assert owner_list.status_code == 200
    assert "ownership-test.csv" in str(owner_list.json())


def test_invalid_bearer_token_is_rejected():
    response = client.get(
        "/api/documents",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401


def test_other_user_cannot_access_document_endpoints():
    email_a = unique_email()
    email_b = unique_email()

    assert register_user(email_a).status_code == 201
    assert register_user(email_b).status_code == 201

    token_a = login_user(email_a).json()["access_token"]
    token_b = login_user(email_b).json()["access_token"]

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    upload = client.post(
        "/api/documents/upload",
        headers=headers_a,
        files={
            "files": (
                "ownership-check.csv",
                b"name,amount\\nTest,100\\n",
                "text/csv",
            )
        },
    )
    assert upload.status_code in (200, 201), upload.text

    result = upload.json()["results"][0]
    assert result["status"] == "uploaded", result
    document_id = result["document_id"]

    # User B must not access or modify User A's document.
    protected_requests = [
        ("GET", f"/api/documents/{document_id}", None),
        ("GET", f"/api/documents/{document_id}/download", None),
        ("GET", f"/api/documents/{document_id}/preview", None),
        ("GET", f"/api/documents/{document_id}/extract", None),
        ("PATCH", f"/api/documents/{document_id}", {
            "filename": "renamed.csv"
        }),
        ("DELETE", f"/api/documents/{document_id}", None),
    ]

    for method, url, payload in protected_requests:
        response = client.request(
            method,
            url,
            headers=headers_b,
            json=payload,
        )
        assert response.status_code == 404, (
            f"{method} {url}: expected 404, got "
            f"{response.status_code}: {response.text}"
        )

    # The document must still be accessible to its owner.
    owner_response = client.get(
        f"/api/documents/{document_id}",
        headers=headers_a,
    )
    assert owner_response.status_code == 200, owner_response.text
