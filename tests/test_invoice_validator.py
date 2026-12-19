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


def test_invalid_invoice_date_requires_manual_review():
    invoice = valid_invoice()
    invoice["date"] = "2026-99-45"

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert result["requires_manual_review"] is True
    assert any(
        "date" in warning.lower() and "invalid" in warning.lower()
        for warning in result["warnings"]
    )


def test_common_day_month_year_date_is_accepted():
    invoice = valid_invoice()
    invoice["date"] = "17/12/2026"

    result = validate_invoice(invoice)

    assert not any(
        "date" in warning.lower()
        for warning in result["warnings"]
    )


def test_whitespace_total_is_treated_as_missing():
    invoice = valid_invoice()
    invoice["total"] = "   "

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert result["requires_manual_review"] is True
    assert any(
        "Missing required field: Total" in warning
        for warning in result["warnings"]
    )
    assert not any(
        "Invalid numeric value for total" in error
        for error in result["errors"]
    )


def test_zero_quantity_requires_manual_review():
    invoice = valid_invoice()
    invoice["items"][0]["quantity"] = 0

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert result["requires_manual_review"] is True
    assert any("quantity" in error.lower() for error in result["errors"])


def test_negative_quantity_requires_manual_review():
    invoice = valid_invoice()
    invoice["items"][0]["quantity"] = -2

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert any("quantity" in error.lower() for error in result["errors"])


def test_invalid_line_item_price_is_detected():
    invoice = valid_invoice()
    invoice["items"][0]["unit_price"] = "not-a-price"

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert any("invalid quantity or unit price" in error.lower()
               for error in result["errors"])


def test_missing_line_item_quantity_requires_review():
    invoice = valid_invoice()
    invoice["items"][0].pop("quantity")

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert result["requires_manual_review"] is True
    assert any("missing quantity" in warning.lower()
               for warning in result["warnings"])
