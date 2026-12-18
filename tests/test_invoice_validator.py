from app.services.invoice_validator import validate_invoice


def valid_invoice():
    return {
        "invoice_number": "INV-001",
        "supplier": "ABC Technologies",
        "date": "2026-12-17",
        "subtotal": 900,
        "tax": 100,
        "total": 1000,
        "currency": "BDT",
        "items": [
            {
                "item": "Keyboard",
                "quantity": 2,
                "unit_price": 450,
            }
        ],
    }


def test_valid_invoice_passes():
    result = validate_invoice(valid_invoice())

    assert result["is_valid"] is True
    assert result["requires_manual_review"] is False
    assert result["errors"] == []
    assert result["warnings"] == []


def test_subtotal_tax_total_mismatch_is_detected():
    invoice = valid_invoice()
    invoice["total"] = 1200

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert result["requires_manual_review"] is True
    assert any(
        "Subtotal plus tax" in error
        for error in result["errors"]
    )


def test_missing_required_fields_require_review():
    invoice = valid_invoice()
    invoice["invoice_number"] = None
    invoice["supplier"] = ""

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert result["requires_manual_review"] is True
    assert any(
        "Invoice number" in warning
        for warning in result["warnings"]
    )
    assert any(
        "Supplier" in warning
        for warning in result["warnings"]
    )


def test_invalid_numeric_total_is_detected():
    invoice = valid_invoice()
    invoice["total"] = "not-a-number"

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert any(
        "Invalid numeric value for total" in error
        for error in result["errors"]
    )


def test_line_item_subtotal_mismatch_is_detected():
    invoice = valid_invoice()
    invoice["items"][0]["unit_price"] = 400

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert any(
        "line item total" in error.lower()
        for error in result["errors"]
    )


def test_negative_amount_is_detected():
    invoice = valid_invoice()
    invoice["subtotal"] = -900

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert any(
        "cannot be negative" in error
        for error in result["errors"]
    )
