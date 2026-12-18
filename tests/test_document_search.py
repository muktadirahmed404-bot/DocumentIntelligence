
from fastapi.testclient import TestClient

import main


client = TestClient(main.app, headers={"X-API-Key": "test-api-key"})


def create_test_document(
    document_id,
    filename,
    extracted_text,
    invoice_data=None,
):
    """Create a Document with required database fields."""
    return main.models.Document(
        document_id=document_id,
        filename=filename,
        stored_filename=f"{document_id}.{'png' if filename.lower().endswith('.png') else 'pdf'}",
        file_type=(
            "image/png"
            if filename.lower().endswith(".png")
            else "application/pdf"
        ),
        file_size=100,
        extracted_text=extracted_text,
        invoice_data=invoice_data,
    )


def cleanup_documents(db, document_ids):
    """Rollback failed transactions before cleaning up test records."""
    db.rollback()

    db.query(main.models.Document).filter(
        main.models.Document.document_id.in_(document_ids)
    ).delete(synchronize_session=False)

    db.commit()


def test_search_finds_matching_document():
    document_id = "test-search-document-001"
    db = main.SessionLocal()

    try:
        db.add(
            create_test_document(
                document_id=document_id,
                filename="sample_invoice.png",
                extracted_text=(
                    "Invoice Number: INV-2026-001\n"
                    "Supplier: ABC Technologies\n"
                    "Item: Computer Mouse\n"
                    "Total: 1000 BDT"
                ),
                invoice_data=(
                    '{"supplier": "ABC Technologies", '
                    '"total": 1000}'
                ),
            )
        )
        db.commit()

        response = client.get(
            "/api/documents/search",
            params={"q": "Computer Mouse"},
        )

        assert response.status_code == 200

        data = response.json()
        assert data["query"] == "Computer Mouse"
        assert data["total_results"] >= 1

        matching_documents = [
            item
            for item in data["results"]
            if item["document_id"] == document_id
        ]

        assert len(matching_documents) == 1
        assert "Computer Mouse" in matching_documents[0]["matched_text"]

    finally:
        cleanup_documents(db, [document_id])
        db.close()


def test_search_returns_no_match():
    response = client.get(
        "/api/documents/search",
        params={"q": "NoSuchKeyword_XYZ_987654"},
    )

    assert response.status_code == 200

    data = response.json()
    assert data["total_results"] == 0
    assert data["results"] == []


def test_search_rejects_empty_query():
    response = client.get(
        "/api/documents/search",
        params={"q": ""},
    )

    assert response.status_code == 422


def test_search_rejects_missing_query():
    response = client.get("/api/documents/search")

    assert response.status_code == 422


def test_search_query_with_only_spaces_returns_no_results():
    response = client.get(
        "/api/documents/search",
        params={"q": "   "},
    )

    assert response.status_code == 422


def test_search_is_case_insensitive():
    document_id = "test-search-case-insensitive"
    db = main.SessionLocal()

    try:
        db.add(
            create_test_document(
                document_id=document_id,
                filename="case_test.pdf",
                extracted_text="UniqueCaseKeywordABC",
            )
        )
        db.commit()

        response = client.get(
            "/api/documents/search",
            params={"q": "uniquecasekeywordabc"},
        )

        assert response.status_code == 200

        data = response.json()
        matching_ids = [
            item["document_id"]
            for item in data["results"]
        ]

        assert document_id in matching_ids

    finally:
        cleanup_documents(db, [document_id])
        db.close()


def test_search_with_long_query_returns_422():
    response = client.get(
        "/api/documents/search",
        params={"q": "a" * 201},
    )

    assert response.status_code == 422


def test_search_pagination_returns_requested_limit():
    document_ids = [
        f"test-pagination-limit-{i}"
        for i in range(3)
    ]
    db = main.SessionLocal()

    try:
        for i, document_id in enumerate(document_ids):
            db.add(
                create_test_document(
                    document_id=document_id,
                    filename=f"pagination_limit_{i}.pdf",
                    extracted_text="PaginationLimitUniqueKeyword",
                )
            )

        db.commit()

        response = client.get(
            "/api/documents/search",
            params={
                "q": "PaginationLimitUniqueKeyword",
                "limit": 2,
                "offset": 0,
            },
        )

        assert response.status_code == 200

        data = response.json()
        assert data["limit"] == 2
        assert data["offset"] == 0
        assert len(data["results"]) == 2
        assert data["total_results"] == 3

    finally:
        cleanup_documents(db, document_ids)
        db.close()


def test_search_pagination_offset_returns_next_page():
    document_ids = [
        f"test-pagination-offset-{i}"
        for i in range(3)
    ]
    db = main.SessionLocal()

    try:
        for i, document_id in enumerate(document_ids):
            db.add(
                create_test_document(
                    document_id=document_id,
                    filename=f"pagination_offset_{i}.pdf",
                    extracted_text="PaginationOffsetUniqueKeyword",
                )
            )

        db.commit()

        first_response = client.get(
            "/api/documents/search",
            params={
                "q": "PaginationOffsetUniqueKeyword",
                "limit": 2,
                "offset": 0,
            },
        )

        second_response = client.get(
            "/api/documents/search",
            params={
                "q": "PaginationOffsetUniqueKeyword",
                "limit": 2,
                "offset": 2,
            },
        )

        assert first_response.status_code == 200
        assert second_response.status_code == 200

        first_data = first_response.json()
        second_data = second_response.json()

        first_ids = {
            item["document_id"]
            for item in first_data["results"]
        }
        second_ids = {
            item["document_id"]
            for item in second_data["results"]
        }

        assert len(first_ids) == 2
        assert len(second_ids) == 1
        assert first_ids.isdisjoint(second_ids)
        assert second_data["offset"] == 2
        assert second_data["total_results"] == 3

    finally:
        cleanup_documents(db, document_ids)
        db.close()


def test_search_pagination_rejects_invalid_parameters():
    invalid_requests = [
        {"q": "anything", "limit": 0},
        {"q": "anything", "limit": 101},
        {"q": "anything", "offset": -1},
    ]

    for params in invalid_requests:
        response = client.get(
            "/api/documents/search",
            params=params,
        )

        assert response.status_code == 422
