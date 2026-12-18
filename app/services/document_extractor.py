import csv
import re
from pathlib import Path

import pandas as pd
import pymupdf
import pytesseract
from PIL import Image


# Tesseract OCR executable location on Windows
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)


def extract_csv(file_path: str) -> dict:
    path = Path(file_path)

    try:
        with path.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:
            reader = csv.DictReader(file)
            rows = list(reader)

        return {
            "filename": path.name,
            "total_rows": len(rows),
            "columns": reader.fieldnames or [],
            "data": rows
        }

    except Exception as error:
        return {
            "filename": path.name,
            "error": str(error)
        }


def extract_excel(file_path: str) -> dict:
    path = Path(file_path)

    try:
        sheets = pd.read_excel(
            path,
            sheet_name=None,
            dtype=str,
            header=None,
            engine="openpyxl"
        )

        result = {}

        for sheet_name, dataframe in sheets.items():
            dataframe = dataframe.fillna("")

            # Remove completely empty rows
            dataframe = dataframe.loc[
                ~(dataframe == "").all(axis=1)
            ].reset_index(drop=True)

            if dataframe.empty:
                result[sheet_name] = {
                    "total_rows": 0,
                    "columns": [],
                    "data": []
                }
                continue

            # Skip an extra row containing A, B, C, D...
            first_row = [
                str(value).strip()
                for value in dataframe.iloc[0].tolist()
            ]

            expected_row = [
                chr(ord("A") + index)
                for index in range(len(first_row))
            ]

            if first_row == expected_row:
                dataframe = dataframe.iloc[1:].reset_index(drop=True)

            if dataframe.empty:
                result[sheet_name] = {
                    "total_rows": 0,
                    "columns": [],
                    "data": []
                }
                continue

            # First remaining row contains column names
            columns = [
                str(value).strip()
                for value in dataframe.iloc[0].tolist()
            ]

            # Replace blank or duplicate column names
            used_columns = set()

            for index, column in enumerate(columns):
                if not column:
                    column = f"column_{index + 1}"

                original = column
                suffix = 2

                while column in used_columns:
                    column = f"{original}_{suffix}"
                    suffix += 1

                columns[index] = column
                used_columns.add(column)

            # Extract remaining rows
            data = dataframe.iloc[1:].copy()
            data.columns = columns

            result[sheet_name] = {
                "total_rows": len(data),
                "columns": columns,
                "data": data.to_dict(orient="records")
            }

        return {
            "filename": path.name,
            "total_sheets": len(result),
            "sheets": result
        }

    except Exception as error:
        return {
            "filename": path.name,
            "error": str(error)
        }


def extract_pdf(file_path: str) -> dict:
    path = Path(file_path)

    try:
        pages = []
        full_text = []
        ocr_pages = 0

        with pymupdf.open(path) as pdf:
            total_pages = len(pdf)

            for page_number, page in enumerate(pdf, start=1):
                # First, extract selectable text
                text = page.get_text("text").strip()
                extraction_method = "text"

                # If no selectable text exists, try OCR
                if not text:
                    pixmap = page.get_pixmap(
                        matrix=pymupdf.Matrix(2, 2),
                        alpha=False
                    )

                    image = Image.frombytes(
                        "RGB",
                        [pixmap.width, pixmap.height],
                        pixmap.samples
                    )

                    text = pytesseract.image_to_string(
                        image,
                        lang="eng"
                    ).strip()

                    extraction_method = "ocr"
                    ocr_pages += 1

                pages.append({
                    "page_number": page_number,
                    "text": text,
                    "character_count": len(text),
                    "extraction_method": extraction_method
                })

                full_text.append(text)

        combined_text = "\n\n".join(full_text)

        return {
            "filename": path.name,
            "total_pages": total_pages,
            "total_characters": len(combined_text),
            "ocr_pages": ocr_pages,
            "text": combined_text,
            "pages": pages
        }

    except Exception as error:
        return {
            "filename": path.name,
            "error": str(error)
        }


def extract_image(file_path: str) -> dict:
    path = Path(file_path)

    try:
        with Image.open(path) as image:
            image_format = image.format
            width, height = image.size

            # Convert to RGB for OCR processing
            processed_image = image.convert("RGB")

            # Extract English text using Tesseract
            extracted_text = pytesseract.image_to_string(
                processed_image,
                lang="eng"
            ).strip()

            return {
                "filename": path.name,
                "image_format": image_format,
                "width": width,
                "height": height,
                "total_characters": len(extracted_text),
                "text": extracted_text,
                "extraction_method": "ocr"
            }

    except Exception as error:
        return {
            "filename": path.name,
            "error": str(error)
        }


def extract_invoice_fields(text: str) -> dict:
    """Extract common invoice fields from OCR or document text."""

    def find_value(pattern: str):
        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE | re.MULTILINE
        )
        return match.group(1).strip() if match else None

    def find_amount(pattern: str):
        value = find_value(pattern)

        if value is None:
            return None

        # Remove currency symbols and thousands separators.
        cleaned = value.replace(",", "").strip()

        try:
            amount = float(cleaned)
            return int(amount) if amount.is_integer() else amount
        except ValueError:
            return None

    invoice_number = find_value(
        r"\bInvoice\s*(?:Number|No\.?|#)\s*[:#-]?\s*"
        r"([A-Z0-9][A-Z0-9/-]*)"
    )

    supplier = find_value(
        r"^\s*Supplier\s*:\s*(.+?)\s*$"
    )

    invoice_date = find_value(
        r"^\s*(?:Invoice\s*)?Date\s*:\s*(.+?)\s*$"
    )

    item_name = find_value(
        r"^\s*Item\s*:\s*(.+?)\s*$"
    )

    quantity = find_amount(
        r"^\s*Quantity\s*:\s*"
        r"(\d+(?:,\d{3})*(?:\.\d+)?)"
    )

    unit_price = find_amount(
        r"^\s*Unit\s*Price\s*:\s*"
        r"(?:BDT|Tk\.?|৳)?\s*"
        r"(\d+(?:,\d{3})*(?:\.\d+)?)"
    )

    total = find_amount(
        r"^\s*Total\s*:\s*"
        r"(?:BDT|Tk\.?|৳)?\s*"
        r"(\d+(?:,\d{3})*(?:\.\d+)?)"
    )

    currency = None

    if re.search(r"\bBDT\b|৳|\bTk\.?", text, re.IGNORECASE):
        currency = "BDT"
    elif re.search(r"\bUSD\b|\$", text, re.IGNORECASE):
        currency = "USD"
    elif re.search(r"\bEUR\b|€", text, re.IGNORECASE):
        currency = "EUR"

    items = []

    if item_name is not None:
        items.append({
            "item": item_name,
            "quantity": quantity,
            "unit_price": unit_price
        })

    return {
        "invoice_number": invoice_number,
        "supplier": supplier,
        "date": invoice_date,
        "items": items,
        "total": total,
        "currency": currency
    }
