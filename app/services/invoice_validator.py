
from decimal import Decimal, InvalidOperation
from datetime import datetime


def _to_decimal(value):
    """Convert a value to Decimal without guessing missing values."""
    if value is None or isinstance(value, bool):
        return None

    if isinstance(value, str):
        value = value.strip().replace(",", "")
        if not value:
            return None

    try:
        number = Decimal(str(value))
        return number if number.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def validate_invoice(invoice: dict, tolerance=Decimal("0.02")) -> dict:
    """Check invoice fields and arithmetic consistency."""
    errors = []
    warnings = []

    if not isinstance(invoice, dict):
        return {
            "is_valid": False,
            "requires_manual_review": True,
            "errors": ["Invoice data must be a JSON object."],
            "warnings": [],
        }

    required_fields = {
        "invoice_number": "Invoice number",
        "supplier": "Supplier",
        "date": "Invoice date",
        "total": "Total",
    }

    for field, label in required_fields.items():
        value = invoice.get(field)
        if value is None or (
            isinstance(value, str) and not value.strip()
        ):
            warnings.append(f"Missing required field: {label}.")

    invoice_date = invoice.get("date")

    if isinstance(invoice_date, str) and invoice_date.strip():
        date_text = invoice_date.strip()
        date_formats = (
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%m/%d/%Y",
            "%d-%m-%Y",
            "%m-%d-%Y",
            "%d %b %Y",
            "%d %B %Y",
            "%b %d, %Y",
            "%B %d, %Y",
        )

        parsed_date = False
        for date_format in date_formats:
            try:
                datetime.strptime(date_text, date_format)
                parsed_date = True
                break
            except ValueError:
                continue

        if not parsed_date:
            warnings.append(
                "Invoice date has an unrecognized or invalid format."
            )

    amounts = {}

    for field in ("subtotal", "tax", "total"):
        value = invoice.get(field)

        if value is None or (
            isinstance(value, str) and not value.strip()
        ):
            amounts[field] = None
            continue

        amount = _to_decimal(value)

        if amount is None:
            errors.append(f"Invalid numeric value for {field}.")
            amounts[field] = None
            continue

        if amount < 0:
            errors.append(f"{field} cannot be negative.")

        amounts[field] = amount

    subtotal = amounts.get("subtotal")
    tax = amounts.get("tax")
    total = amounts.get("total")

    if (
        subtotal is not None
        and tax is not None
        and total is not None
        and abs(subtotal + tax - total) > tolerance
    ):
        errors.append(
            "Subtotal plus tax does not match the invoice total."
        )

    items = invoice.get("items")
    calculated_items_total = Decimal("0")
    valid_items_total = True

    if items is not None:
        if not isinstance(items, list):
            errors.append("Invoice items must be a list.")
            valid_items_total = False
        else:
            for index, item in enumerate(items, start=1):
                if not isinstance(item, dict):
                    errors.append(
                        f"Line item {index} must be an object."
                    )
                    valid_items_total = False
                    continue

                quantity_value = item.get("quantity")
                price_value = item.get("unit_price")

                if quantity_value is None or price_value is None:
                    warnings.append(
                        f"Line item {index} has missing quantity "
                        "or unit price."
                    )
                    valid_items_total = False
                    continue

                quantity = _to_decimal(quantity_value)
                unit_price = _to_decimal(price_value)

                if quantity is None or unit_price is None:
                    errors.append(
                        f"Line item {index} has an invalid quantity "
                        "or unit price."
                    )
                    valid_items_total = False
                    continue

                if quantity <= 0:
                    errors.append(
                        f"Line item {index} quantity must be "
                        "greater than zero."
                    )
                    valid_items_total = False

                if unit_price < 0:
                    errors.append(
                        f"Line item {index} unit price cannot be negative."
                    )
                    valid_items_total = False

                calculated_items_total += quantity * unit_price

            if (
                valid_items_total
                and items
                and subtotal is not None
                and abs(calculated_items_total - subtotal) > tolerance
            ):
                errors.append(
                    "Calculated line item total does not match "
                    "the subtotal."
                )

    return {
        "is_valid": not errors and not warnings,
        "requires_manual_review": bool(errors or warnings),
        "errors": errors,
        "warnings": warnings,
    }
