
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

import main

client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def test_list_documents_includes_existing_document():
    document_id = "test-list-document-001"
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)

        document = main.models.Document(
            document_id=document_id,
            filename="list_test.pdf",
            stored_filename="test-list-document-001.pdf",
            file_type=".pdf",
            file_size=512,
            status="uploaded",
        )

        db.add(document)
        db.commit()

        response = client.get("/api/documents")

        assert response.status_code == 200

        data = response.json()
        assert data["total_documents"] >= 1

        result = next(
            item for item in data["documents"]
            if item["document_id"] == document_id
        )

        assert result["filename"] == "list_test.pdf"
        assert result["status"] == "uploaded"

    finally:
        db.query(main.models.Document).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_list_documents_returns_empty_list_when_no_documents_exist():
    document_id = "test-list-empty-document-001"
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter_by(
            document_id=document_id
        ).delete(synchronize_session=False)
        db.commit()

        response = client.get("/api/documents")

        assert response.status_code == 200

        data = response.json()
        assert "documents" in data
        assert data["total_documents"] == len(data["documents"])

    finally:
        db.close()


def test_list_documents_returns_multiple_documents():
    document_ids = [
        "test-list-multiple-001",
        "test-list-multiple-002",
    ]
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()

        db.add_all([
            main.models.Document(
                document_id=document_ids[0],
                filename="first.pdf",
                stored_filename="test-list-multiple-001.pdf",
                file_type=".pdf",
                file_size=100,
                status="uploaded",
            ),
            main.models.Document(
                document_id=document_ids[1],
                filename="second.pdf",
                stored_filename="test-list-multiple-002.pdf",
                file_type=".pdf",
                file_size=200,
                status="extracted",
            ),
        ])
        db.commit()

        response = client.get("/api/documents")

        assert response.status_code == 200

        data = response.json()
        returned_ids = {
            item["document_id"] for item in data["documents"]
        }

        assert set(document_ids).issubset(returned_ids)

    finally:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_list_documents_total_matches_returned_count():
    response = client.get("/api/documents")

    assert response.status_code == 200

    data = response.json()
    assert data["total_documents"] == len(data["documents"])


def test_list_documents_orders_newest_first():
    document_ids = [
        "test-list-order-old",
        "test-list-order-new",
    ]
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()

        now = datetime.now(timezone.utc)

        old_document = main.models.Document(
            document_id=document_ids[0],
            filename="older.pdf",
            stored_filename="test-list-order-old.pdf",
            file_type=".pdf",
            file_size=100,
            status="uploaded",
            uploaded_at=now - timedelta(days=1),
        )

        new_document = main.models.Document(
            document_id=document_ids[1],
            filename="newer.pdf",
            stored_filename="test-list-order-new.pdf",
            file_type=".pdf",
            file_size=200,
            status="uploaded",
            uploaded_at=now,
        )

        db.add_all([old_document, new_document])
        db.commit()

        response = client.get("/api/documents")

        assert response.status_code == 200

        returned_ids = [
            item["document_id"]
            for item in response.json()["documents"]
        ]

        assert returned_ids.index(document_ids[1]) < (
            returned_ids.index(document_ids[0])
        )

    finally:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()
        db.close()
        
def test_list_documents_pagination_returns_correct_pages():
    document_ids = [
        "00000000-pagination-test-001",
        "00000000-pagination-test-002",
        "00000000-pagination-test-003",
    ]
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()

        db.add_all([
            main.models.Document(
                document_id=document_ids[0],
                filename="pagination_a.pdf",
                stored_filename=f"{document_ids[0]}.pdf",
                file_type=".pdf",
                file_size=100,
                status="uploaded",
            ),
            main.models.Document(
                document_id=document_ids[1],
                filename="pagination_b.pdf",
                stored_filename=f"{document_ids[1]}.pdf",
                file_type=".pdf",
                file_size=200,
                status="uploaded",
            ),
            main.models.Document(
                document_id=document_ids[2],
                filename="pagination_c.pdf",
                stored_filename=f"{document_ids[2]}.pdf",
                file_type=".pdf",
                file_size=300,
                status="uploaded",
            ),
        ])
        db.commit()

        first_response = client.get(
            "/api/documents",
            params={
                "limit": 2,
                "offset": 0,
                "sort_by": "document_id",
                "order": "asc",
            },
        )

        second_response = client.get(
            "/api/documents",
            params={
                "limit": 2,
                "offset": 2,
                "sort_by": "document_id",
                "order": "asc",
            },
        )

        assert first_response.status_code == 200
        assert second_response.status_code == 200

        first_data = first_response.json()
        second_data = second_response.json()

        assert first_data["limit"] == 2
        assert first_data["offset"] == 0
        assert second_data["limit"] == 2
        assert second_data["offset"] == 2

        first_ids = [
            item["document_id"] for item in first_data["documents"]
        ]
        second_ids = [
            item["document_id"] for item in second_data["documents"]
        ]

        assert len(first_ids) == 2
        assert not set(first_ids).intersection(second_ids)

        combined_ids = first_ids + second_ids
        assert combined_ids[:3] == document_ids

    finally:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_list_documents_sorts_filenames_ascending():
    document_ids = [
        "test-sort-ascending-001",
        "test-sort-ascending-002",
        "test-sort-ascending-003",
    ]
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()

        filenames = [
            "sort_zebra.pdf",
            "sort_apple.pdf",
            "sort_mango.pdf",
        ]

        db.add_all([
            main.models.Document(
                document_id=document_id,
                filename=filename,
                stored_filename=f"{document_id}.pdf",
                file_type=".pdf",
                file_size=100,
                status="uploaded",
            )
            for document_id, filename in zip(document_ids, filenames)
        ])
        db.commit()

        response = client.get(
            "/api/documents",
            params={
                "limit": 100,
                "offset": 0,
                "sort_by": "filename",
                "order": "asc",
            },
        )

        assert response.status_code == 200

        data = response.json()
        assert data["sort_by"] == "filename"
        assert data["order"] == "asc"

        returned_documents = {
            item["document_id"]: item["filename"]
            for item in data["documents"]
            if item["document_id"] in document_ids
        }

        actual_order = [
            document_id
            for document_id, filename in sorted(
                returned_documents.items(),
                key=lambda item: item[1],
            )
        ]

        expected_order = [
            "test-sort-ascending-002",
            "test-sort-ascending-003",
            "test-sort-ascending-001",
        ]

        assert actual_order == expected_order

    finally:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_list_documents_sorts_filenames_descending():
    document_ids = [
        "test-sort-descending-001",
        "test-sort-descending-002",
        "test-sort-descending-003",
    ]
    db = main.SessionLocal()

    try:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()

        filenames = [
            "sort_zebra.pdf",
            "sort_apple.pdf",
            "sort_mango.pdf",
        ]

        db.add_all([
            main.models.Document(
                document_id=document_id,
                filename=filename,
                stored_filename=f"{document_id}.pdf",
                file_type=".pdf",
                file_size=100,
                status="uploaded",
            )
            for document_id, filename in zip(document_ids, filenames)
        ])
        db.commit()

        response = client.get(
            "/api/documents",
            params={
                "limit": 100,
                "offset": 0,
                "sort_by": "filename",
                "order": "desc",
            },
        )

        assert response.status_code == 200

        data = response.json()
        assert data["sort_by"] == "filename"
        assert data["order"] == "desc"

        returned_documents = {
            item["document_id"]: item["filename"]
            for item in data["documents"]
            if item["document_id"] in document_ids
        }

        actual_order = [
            document_id
            for document_id, filename in sorted(
                returned_documents.items(),
                key=lambda item: item[1],
                reverse=True,
            )
        ]

        expected_order = [
            "test-sort-descending-001",
            "test-sort-descending-003",
            "test-sort-descending-002",
        ]

        assert actual_order == expected_order

    finally:
        db.query(main.models.Document).filter(
            main.models.Document.document_id.in_(document_ids)
        ).delete(synchronize_session=False)
        db.commit()
        db.close()

def test_list_documents_rejects_invalid_sort_by():
    response = client.get(
        "/api/documents",
        params={"sort_by": "invalid_column"},
    )

    assert response.status_code == 422
    assert "Invalid sort_by" in response.json()["detail"]


def test_list_documents_rejects_invalid_order():
    response = client.get(
        "/api/documents",
        params={"order": "random"},
    )

    assert response.status_code == 422
    assert "Invalid order" in response.json()["detail"]


def test_list_documents_rejects_limit_below_minimum():
    response = client.get(
        "/api/documents",
        params={"limit": 0},
    )

    assert response.status_code == 422


def test_list_documents_rejects_negative_offset():
    response = client.get(
        "/api/documents",
        params={"offset": -1},
    )

    assert response.status_code == 422


