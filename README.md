# Document Intelligence API

A Python-based document processing API built with FastAPI. It supports document uploads, text extraction, OCR, invoice data extraction, document search, preview, download, update, and deletion.

## Features

- Upload PDF, image, CSV, and Excel documents.
- Validate file extensions, content signatures, and file sizes.
- Extract text from PDFs and images using text extraction and OCR.
- Extract tabular data from CSV and Excel files.
- Extract structured invoice information.
- List, search, sort, and paginate documents.
- Preview supported documents and download uploaded files.
- View document metadata and update filenames.
- Delete document records and associated files.
- Automated tests for API functionality and validation.

## Technology Stack

- Python
- FastAPI
- SQLAlchemy
- SQLite
- pandas
- PyMuPDF
- pytesseract
- Pillow
- openpyxl
- pytest

## Prerequisites

- Python 3.14 or a compatible Python version.
- Tesseract OCR installed for image OCR and scanned-PDF OCR.
- Windows PowerShell is used in the commands below.

The current application expects Tesseract at:

`C:\Program Files\Tesseract-OCR\tesseract.exe`

If Tesseract is installed elsewhere, update the configured executable path in the application.

## Installation

Open PowerShell in the project root.

Create a virtual environment:

```powershell
python -m venv .venv
```

Activate it:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install application dependencies:

```powershell
python -m pip install -r requirements.txt
```

For development and testing:

```powershell
python -m pip install -r requirements-dev.txt
```

## Run the Application

Set an API key for this PowerShell session (the generated key is printed so you can save it securely):

```powershell
$env:DOCUMENT_INTELLIGENCE_API_KEY = (& .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))").Trim()
Write-Host $env:DOCUMENT_INTELLIGENCE_API_KEY
```

Start the API on localhost in the same PowerShell session:

```powershell
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Open the interactive API documentation:

http://127.0.0.1:8000/docs

The application runs locally at:

http://127.0.0.1:8000

Health check:

http://127.0.0.1:8000/health

## Database and File Storage

The application uses SQLite for document metadata and local storage for uploaded files.

Database location:

`app/storage/documents.db`

Uploaded files are stored under:

`app/storage/uploads/`

Keep the database and uploaded files backed up together. Do not manually modify the database while the application is running.

## Run Tests

Run the full test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

The project test suite covers uploads, validation, document details, deletion, downloads, previews, extraction, searching, sorting, pagination, and updates.

## Supported Uploads

The application is configured for PDF, JPEG, PNG, TIFF, CSV, XLSX, and XLS files, subject to the validation and extraction capabilities of each handler.

The maximum upload size is 50 MB per file.

OCR results depend on document quality, language, and the installed Tesseract language data. Scanned documents may produce imperfect text.

## Security Notes

- All `/api/*` endpoints require the `X-API-Key` header. Configure `DOCUMENT_INTELLIGENCE_API_KEY` before using API endpoints; requests fail closed if the server key is missing.
- The `/` and `/health` endpoints remain public.
- This is shared API-key protection, not individual user authentication or per-user document isolation. Anyone holding the key has the same access to documents.
- Run on localhost for local development and demonstration. Do not expose this application directly to the public internet or use it for real users' documents until per-user authorization, document isolation, request/resource limits, and production deployment controls are implemented.
- Keep uploaded documents, the SQLite database, and the API key private.

## Current Status

As of December 18, 2026, all 101 automated tests pass. One Starlette deprecation warning remains in the current dependency stack. Passing tests do not guarantee that every production security or performance risk has been eliminated.

A passing test suite does not guarantee that every production security or performance risk has been eliminated.

