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

Start the API on localhost:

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

- The API currently does not implement user authentication or authorization.
- Run it on localhost for local development and demonstration.
- Do not expose this application directly to the public internet or deploy it with real users' documents until authentication, authorization, per-user document isolation, and production deployment controls are implemented.
- Keep uploaded documents and the SQLite database private.
- Use a production server configuration and appropriate resource limits before deployment.

## Current Status

As of December 18, 2026, the automated test suite passes all 87 tests in the current development environment. One Starlette deprecation warning remains in the test output.

A passing test suite does not guarantee that every production security or performance risk has been eliminated.
