import csv
import logging
import re
import zipfile
from pathlib import Path

import pandas as pd
import pymupdf
import pytesseract
from PIL import Image


# Resource limits for untrusted uploaded documents.
MAX_CSV_ROWS = 100_000
MAX_EXCEL_SHEETS = 20
MAX_EXCEL_ROWS = 100_000
MAX_EXCEL_COLUMNS = 200
MAX_EXCEL_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_PDF_PAGES = 200
MAX_PDF_PAGE_DIMENSION_POINTS = 2_000
MAX_IMAGE_PIXELS = 40_000_000

logger = logging.getLogger(__name__)


def _safe_error(path: Path, document_type: str, error: Exception) -> dict:
    # Keep diagnostics in server logs, not in public API responses.
    logger.warning(
        "%s extraction failed for %s: %s",
        document_type,
        path.name,
        type(error).__name__,
    )
    return {
        "filename": path.name,
        "error": f"Unable to process this {document_type} file.",
    }


def _check_excel_archive(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        total_uncompressed = sum(member.file_size for member in members)

        if total_uncompressed > MAX_EXCEL_UNCOMPRESSED_BYTES:
            raise ValueError("Excel archive exceeds the allowed uncompressed size.")
        if len(members) > 5_000:
            raise ValueError("Excel archive contains too many entries.")

        for member in members:
            if (
                member.file_size > 1_000_000
                and member.file_size / max(member.compress_size, 1) > 200
            ):
                raise ValueError("Excel archive compression ratio is too high.")

        names = set(archive.namelist())
        if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
            raise ValueError("Invalid Excel workbook structure.")

        worksheet_count = sum(
            name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
            for name in names
        )
        if worksheet_count > MAX_EXCEL_SHEETS:
            raise ValueError("Excel workbook contains too many worksheets.")


# Tesseract executable: configure TESSERACT_CMD on the deployment server.
import os

pytesseract.pytesseract.tesseract_cmd = os.getenv(
    "TESSERACT_CMD",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)


def extract_csv(file_path: str) -> dict:
    path = Path(file_path)
    try:
        rows = []
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            columns = reader.fieldnames or []
            for row_number, row in enumerate(reader, start=1):
                if row_number > MAX_CSV_ROWS:
                    return {
                        "filename": path.name,
                        "error": f"CSV exceeds the {MAX_CSV_ROWS}-row limit.",
                    }
                rows.append(row)
        return {
            "filename": path.name,
            "total_rows": len(rows),
            "columns": columns,
            "data": rows,
        }
    except Exception as error:
        return _safe_error(path, "CSV", error)


def extract_excel(file_path: str) -> dict:
    path = Path(file_path)
    try:
        _check_excel_archive(path)
        sheets = pd.read_excel(
            path, sheet_name=None, dtype=str, header=None, engine="openpyxl"
        )
        if len(sheets) > MAX_EXCEL_SHEETS:
            raise ValueError("Excel workbook contains too many worksheets.")

        result = {}
        for sheet_name, dataframe in sheets.items():
            if len(dataframe) > MAX_EXCEL_ROWS or len(dataframe.columns) > MAX_EXCEL_COLUMNS:
                raise ValueError("Excel worksheet exceeds the row or column limit.")

            dataframe = dataframe.fillna("")
            dataframe = dataframe.loc[~(dataframe == "").all(axis=1)].reset_index(drop=True)
            if dataframe.empty:
                result[sheet_name] = {"total_rows": 0, "columns": [], "data": []}
                continue

            first_row = [str(value).strip() for value in dataframe.iloc[0].tolist()]
            expected_row = [
                chr(ord("A") + index) if index < 26 else f"COL{index + 1}"
                for index in range(len(first_row))
            ]
            if first_row == expected_row:
                dataframe = dataframe.iloc[1:].reset_index(drop=True)

            if dataframe.empty:
                result[sheet_name] = {"total_rows": 0, "columns": [], "data": []}
                continue

            columns = [str(value).strip() for value in dataframe.iloc[0].tolist()]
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

            data = dataframe.iloc[1:].copy()
            data.columns = columns
            if len(data) > MAX_EXCEL_ROWS:
                raise ValueError("Excel worksheet exceeds the row limit.")
            result[sheet_name] = {
                "total_rows": len(data),
                "columns": columns,
                "data": data.to_dict(orient="records"),
            }

        return {"filename": path.name, "total_sheets": len(result), "sheets": result}
    except Exception as error:
        return _safe_error(path, "Excel", error)


def extract_pdf(file_path: str) -> dict:
    path = Path(file_path)
    try:
        pages = []
        full_text = []
        ocr_pages = 0
        with pymupdf.open(path) as pdf:
            total_pages = len(pdf)
            if total_pages > MAX_PDF_PAGES:
                return {
                    "filename": path.name,
                    "error": f"PDF exceeds the {MAX_PDF_PAGES}-page limit.",
                }

            for page_number, page in enumerate(pdf, start=1):
                if (
                    page.rect.width > MAX_PDF_PAGE_DIMENSION_POINTS
                    or page.rect.height > MAX_PDF_PAGE_DIMENSION_POINTS
                ):
                    return {
                        "filename": path.name,
                        "error": "PDF page dimensions exceed the processing limit.",
                    }

                text = page.get_text("text").strip()
                extraction_method = "text"
                if not text:
                    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                    image = Image.frombytes(
                        "RGB", [pixmap.width, pixmap.height], pixmap.samples
                    )
                    text = pytesseract.image_to_string(image, lang="eng").strip()
                    extraction_method = "ocr"
                    ocr_pages += 1

                pages.append({
                    "page_number": page_number,
                    "text": text,
                    "character_count": len(text),
                    "extraction_method": extraction_method,
                })
                full_text.append(text)

        combined_text = "\n\n".join(full_text)
        return {
            "filename": path.name,
            "total_pages": total_pages,
            "total_characters": len(combined_text),
            "ocr_pages": ocr_pages,
            "text": combined_text,
            "pages": pages,
        }
    except Exception as error:
        return _safe_error(path, "PDF", error)


def extract_image(file_path: str) -> dict:
    path = Path(file_path)
    try:
        with Image.open(path) as image:
            image_format = image.format
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                return {
                    "filename": path.name,
                    "error": (
                        f"Image exceeds the {MAX_IMAGE_PIXELS}-pixel limit "
                        "or has invalid dimensions."
                    ),
                }

            processed_image = image.convert("RGB")
            extracted_text = pytesseract.image_to_string(
                processed_image, lang="eng"
            ).strip()
            return {
                "filename": path.name,
                "image_format": image_format,
                "width": width,
                "height": height,
                "total_characters": len(extracted_text),
                "text": extracted_text,
                "extraction_method": "ocr",
            }
    except Exception as error:
        return _safe_error(path, "image", error)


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
