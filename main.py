
import hmac
import json
import os
import jwt

from datetime import timedelta
from pwdlib import PasswordHash
from fastapi import Header, Request, status

import uuid
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from io import BytesIO
from typing import Any
from starlette.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware


from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    UploadFile,
    Query,
    Header,
    Request,
)

from fastapi.responses import FileResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app import models
from app.services.document_extractor import (
    extract_csv,
    extract_excel,
    extract_pdf,
    extract_image,
    extract_invoice_fields,
)
from app.services.invoice_validator import validate_invoice

# --------------------------------------------------
# Application and database setup
# --------------------------------------------------

app = FastAPI(
    title="Document Intelligence API",
    description=(
        "Upload documents, extract text and invoice fields, "
        "store document data, search documents, preview and "
        "download documents, and manage document metadata."
    ),
    version="1.7.0",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "app" / "storage" / "uploads"))).resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 50 * 1024 * 1024
MAX_UPLOAD_FILES = 10
MAX_UPLOAD_REQUEST_SIZE = 105 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".tif",
    ".tiff",
    ".csv",
    ".xlsx",
    ".xls",
}

IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".tif",
    ".tiff",
}

SORTABLE_FIELDS = {
    "uploaded_at": models.Document.uploaded_at,
    "filename": models.Document.filename,
    "document_id": models.Document.document_id,
    "file_type": models.Document.file_type,
}

Base.metadata.create_all(bind=engine)

class UploadRequestTooLarge(Exception):
    """Raised when an upload request exceeds the configured limit."""


class UploadRequestSizeLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] != "/api/documents/upload"
        ):
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        content_length = headers.get(b"content-length")

        if content_length is not None:
            try:
                length = int(content_length)
                if length < 0:
                    raise ValueError
            except ValueError:
                response = JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
                await response(scope, receive, send)
                return

            if length > MAX_UPLOAD_REQUEST_SIZE:
                response = JSONResponse(
                    status_code=413,
                    content={
                        "detail": "Upload request exceeds the size limit."
                    },
                )
                await response(scope, receive, send)
                return

        total_size = 0
        response_started = False

        async def limited_receive():
            nonlocal total_size

            message = await receive()

            if message["type"] == "http.request":
                total_size += len(message.get("body", b""))

                if total_size > MAX_UPLOAD_REQUEST_SIZE:
                    raise UploadRequestTooLarge

            return message

        async def tracked_send(message):
            nonlocal response_started

            if message["type"] == "http.response.start":
                response_started = True

            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except UploadRequestTooLarge:
            # A response cannot be replaced after it has started.
            if response_started:
                return

            response = JSONResponse(
                status_code=413,
                content={
                    "detail": "Upload request exceeds the size limit."
                },
            )
            await response(scope, receive, send)


app.add_middleware(UploadRequestSizeLimitMiddleware)


# --------------------------------------------------
# API-key protection for all /api/* endpoints
# --------------------------------------------------

api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
)



def require_api_key(
    request: Request,
    api_key: str | None = Depends(api_key_header),
    authorization: str | None = Header(default=None),
) -> None:
    # Bearer token থাকলে সেটি যাচাই করো।
    if authorization is not None:
        user = get_authenticated_user(authorization)
        request.state.user_id = user.id
        request.state.auth_method = "bearer"
        return

    # Bearer token না থাকলে আগের API-key নিয়ম অনুসরণ করো।
    expected_key = os.getenv("DOCUMENT_INTELLIGENCE_API_KEY")

    if not expected_key:
        raise HTTPException(
            status_code=503,
            detail="API key is not configured on the server.",
        )

    if not api_key or not hmac.compare_digest(api_key, expected_key):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid API key.",
        )

    request.state.user_id = None
    request.state.auth_method = "api_key"




# --------------------------------------------------
# User authentication
# --------------------------------------------------

password_hasher = PasswordHash.recommended()


class AuthRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)


def create_access_token(user: models.User) -> str:
    secret = os.getenv("DOCUMENT_INTELLIGENCE_JWT_SECRET")

    if not secret or len(secret) < 32:
        raise HTTPException(
            status_code=503,
            detail="JWT secret is not configured correctly.",
        )

    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user.id),
        "email": user.email,
        "iat": now,
        "exp": now + timedelta(hours=1),
    }

    return jwt.encode(payload, secret, algorithm="HS256")


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def register_user(payload: AuthRequest):
    db = SessionLocal()

    try:
        email = payload.email.strip().lower()

        if not email or "@" not in email:
            raise HTTPException(
                status_code=422,
                detail="A valid email address is required.",
            )

        existing_user = (
            db.query(models.User)
            .filter(models.User.email == email)
            .first()
        )

        if existing_user:
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists.",
            )

        user = models.User(
            email=email,
            password_hash=password_hasher.hash(payload.password),
            is_active=1,
        )

        db.add(user)
        db.commit()

        return {
            "message": "Registration successful."
        }

    finally:
        db.close()


@app.post("/api/auth/login")
def login_user(payload: AuthRequest):
    db = SessionLocal()

    try:
        email = payload.email.strip().lower()

        user = (
            db.query(models.User)
            .filter(models.User.email == email)
            .first()
        )

        if not user or not user.is_active:
            raise HTTPException(
                status_code=401,
                detail="Invalid email or password.",
            )

        if not password_hasher.verify(
            payload.password,
            user.password_hash,
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid email or password.",
            )

        return {
            "access_token": create_access_token(user),
            "token_type": "bearer",
        }

    finally:
        db.close()


def get_authenticated_user(
    authorization: str | None,
) -> models.User | None:
    if not authorization:
        return None

    parts = authorization.split()

    if (
        len(parts) != 2
        or parts[0].lower() != "bearer"
        or not parts[1]
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid authorization header.",
        )

    secret = os.getenv("DOCUMENT_INTELLIGENCE_JWT_SECRET")

    if not secret or len(secret) < 32:
        raise HTTPException(
            status_code=503,
            detail="JWT secret is not configured correctly.",
        )

    try:
        payload = jwt.decode(
            parts[1],
            secret,
            algorithms=["HS256"],
        )

        user_id = int(payload["sub"])

    except (
        jwt.InvalidTokenError,
        ValueError,
        KeyError,
        TypeError,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token.",
        )

    db = SessionLocal()

    try:
        user = (
            db.query(models.User)
            .filter(
                models.User.id == user_id,
                models.User.is_active == 1,
            )
            .first()
        )

        if not user:
            raise HTTPException(
                status_code=401,
                detail="User account is unavailable.",
            )

        return user

    finally:
        db.close()

# --------------------------------------------------
# Request models
# --------------------------------------------------

# Request models

class InvoiceCorrectionRequest(BaseModel):
    invoice_number: str | None = None
    supplier: str | None = None
    date: str | None = None
    subtotal: str | int | float | None = None
    tax: str | int | float | None = None
    total: str | int | float | None = None
    currency: str | None = None
    items: list[Any] | None = None


class DocumentUpdateRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Filename cannot be empty.")
        if "/" in value or "\\" in value:
            raise ValueError(
                "Filename must not contain a directory path."
            )
        if value in {".", ".."}:
            raise ValueError("Invalid filename.")
        if "\x00" in value:
            raise ValueError("Filename contains an invalid character.")
        return value


# --------------------------------------------------
# File validation
# --------------------------------------------------

def validate_file_signature(extension: str, content: bytes) -> bool:
    """
    Perform a basic file signature/content check.

    This is not a malware scan and does not prove that a
    document is completely valid or safe to process.
    """

    if not content:
        return False

    extension = extension.lower()

    if extension == ".pdf":
        return content.startswith(b"%PDF-")

    if extension == ".png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")

    if extension in {".jpg", ".jpeg"}:
        return content.startswith(b"\xff\xd8\xff")

    if extension in {".tif", ".tiff"}:
        return (
            content.startswith(b"II\x2a\x00")
            or content.startswith(b"MM\x00\x2a")
        )

    if extension == ".xls":
        return content.startswith(
            b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        )

    if extension == ".xlsx":
        # XLSX files are ZIP containers. Check the ZIP signature
        # and confirm that the content is readable as a ZIP file.
        if not content.startswith(b"PK\x03\x04"):
            return False

        try:
            with zipfile.ZipFile(BytesIO(content)) as archive:
                names = set(archive.namelist())

                return (
                    "[Content_Types].xml" in names
                    and "xl/workbook.xml" in names
                )
        except (zipfile.BadZipFile, OSError, ValueError):
            return False

    if extension == ".csv":
        # CSV is text; it does not have a fixed binary signature.
        if b"\x00" in content:
            return False

        try:
            content.decode("utf-8-sig")
            return True
        except UnicodeDecodeError:
            return False

    return False


# --------------------------------------------------
# Database helper functions
# --------------------------------------------------


def get_document(
    document_id: str,
    db: Session,
    request: Request,
):
    query = db.query(models.Document).filter(
        models.Document.document_id == document_id
    )

    # Logged-in users can access only their own documents.
    if getattr(request.state, "auth_method", None) == "bearer":
        query = query.filter(
            models.Document.owner_id == request.state.user_id
        )

    document = query.first()

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found.",
        )

    return document



def document_to_dict(document):
    return {
        "document_id": document.document_id,
        "filename": document.filename,
        "stored_filename": document.stored_filename,
        "file_type": document.file_type,
        "file_size": document.file_size,
        "status": document.status,
        "uploaded_at": (
            document.uploaded_at.isoformat()
            if document.uploaded_at
            else None
        ),
    }


def get_file_path(document):
    # Stored filenames should be generated by the application.
    # Do not allow a database value to escape the upload directory.
    stored_filename = document.stored_filename

    if (
        not stored_filename
        or Path(stored_filename).name != stored_filename
        or "/" in stored_filename
        or "\\" in stored_filename
    ):
        raise HTTPException(
            status_code=404,
            detail="The uploaded file could not be found on disk.",
        )

    upload_root = UPLOAD_DIR.resolve()
    file_path = (upload_root / stored_filename).resolve()

    if file_path.parent != upload_root or not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="The uploaded file could not be found on disk.",
        )

    return file_path


def save_extraction(
    document,
    extracted_text,
    db,
    invoice=None,
):
    document.extracted_text = extracted_text
    document.status = "extracted"

    if invoice is not None:
        document.invoice_data = json.dumps(
            invoice,
            ensure_ascii=False,
        )

    db.commit()
    db.refresh(document)


def get_invoice_data(document):
    if not document.invoice_data:
        return None

    try:
        return json.loads(document.invoice_data)
    except (json.JSONDecodeError, TypeError):
        return None


# --------------------------------------------------
# Basic endpoints
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "Document Intelligence API is running."
    }


@app.get("/health")
def health():
    return {
        "status": "healthy"
    }


# --------------------------------------------------
# Upload documents
# --------------------------------------------------


@app.post("/api/documents/upload", dependencies=[Depends(require_api_key)])
async def upload_documents(
    request: Request,
    files: list[UploadFile] = File(...),
):

    if len(files) > MAX_UPLOAD_FILES:
        for file in files:
            await file.close()

        raise HTTPException(
            status_code=413,
            detail="A maximum of 10 files can be uploaded per request.",
        )

    db = SessionLocal()
    results = []
    try:
        for file in files:
            try:
                if not file.filename:
                    results.append({
                        "filename": None,
                        "status": "failed",
                        "error": "Filename is missing.",
                    })
                    continue

                # Normalize both Windows and Unix path separators.
                original_filename = (
                    file.filename.replace("\\", "/").rsplit("/", 1)[-1]
                )
                extension = Path(original_filename).suffix.lower()

                if (
                    not original_filename
                    or original_filename in {".", ".."}
                    or "\x00" in original_filename
                ):
                    results.append({
                        "filename": None,
                        "status": "failed",
                        "error": "Invalid filename.",
                    })
                    continue

                if extension not in ALLOWED_EXTENSIONS:
                    results.append({
                        "filename": original_filename,
                        "status": "failed",
                        "error": "Unsupported file type.",
                    })
                    continue

                # Read at most 50 MB + 1 byte. This avoids loading
                # an arbitrarily large file into memory.
                content = await file.read(MAX_FILE_SIZE + 1)

                if not content:
                    results.append({
                        "filename": original_filename,
                        "status": "failed",
                        "error": "The uploaded file is empty.",
                    })
                    continue

                if len(content) > MAX_FILE_SIZE:
                    results.append({
                        "filename": original_filename,
                        "status": "failed",
                        "error": "File size exceeds the 50 MB limit.",
                    })
                    continue

                if not validate_file_signature(extension, content):
                    results.append({
                        "filename": original_filename,
                        "status": "failed",
                        "error": (
                            "File content does not match the "
                            "file extension or the file format is invalid."
                        ),
                    })
                    continue

                document_id = str(uuid.uuid4())
                stored_filename = f"{document_id}{extension}"
                file_path = UPLOAD_DIR / stored_filename

                try:
                    # Exclusive creation avoids overwriting an existing file.
                    with file_path.open("xb") as output_file:
                        output_file.write(content)

                    document = models.Document(
                        document_id=document_id,
                        filename=original_filename,
                        stored_filename=stored_filename,
                        file_type=extension,
                        file_size=len(content),
                        status="uploaded",
                        uploaded_at=datetime.now(timezone.utc),
                        owner_id=getattr(request.state, "user_id", None),
                    )

                    db.add(document)
                    db.commit()
                    db.refresh(document)

                    results.append({
                        **document_to_dict(document),
                        "status": "uploaded",
                    })

                except Exception:
                    db.rollback()

                    if file_path.exists():
                        try:
                            file_path.unlink()
                        except OSError:
                            pass

                    results.append({
                        "filename": original_filename,
                        "status": "failed",
                        "error": "Could not save the uploaded document.",
                    })

            finally:
                await file.close()

    finally:
        db.close()

    return {
        "message": "Upload request processed.",
        "total_files": len(results),
        "results": results,
    }


# --------------------------------------------------
# List documents with pagination and sorting
# --------------------------------------------------

@app.get("/api/documents", dependencies=[Depends(require_api_key)])
def list_documents(
    request: Request,
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort_by: str = Query("uploaded_at"),
    order: str = Query("desc"),
):
    if sort_by not in SORTABLE_FIELDS:
        raise HTTPException(
            status_code=422,
            detail=(
                "Invalid sort_by value. Allowed values: "
                "uploaded_at, filename, document_id, file_type."
            ),
        )

    if order not in {"asc", "desc"}:
        raise HTTPException(
            status_code=422,
            detail="Invalid order value. Use 'asc' or 'desc'.",
        )

    db = SessionLocal()

    try:
        query = db.query(models.Document)

        if getattr(request.state, "auth_method", None) == "bearer":
            query = query.filter(
                models.Document.owner_id == request.state.user_id
            )

        total_documents = query.count()

        sort_column = SORTABLE_FIELDS[sort_by]


        if order == "asc":
            ordered_query = query.order_by(sort_column.asc())
        else:
            ordered_query = query.order_by(sort_column.desc())

        # Deterministic secondary ordering for stable pagination.
        if sort_by != "document_id":
            ordered_query = ordered_query.order_by(
                models.Document.document_id.asc()
            )

        documents = (
            ordered_query
            .offset(offset)
            .limit(limit)
            .all()
        )

        return {
            "total_documents": total_documents,
            "limit": limit,
            "offset": offset,
            "sort_by": sort_by,
            "order": order,
            "documents": [
                document_to_dict(document)
                for document in documents
            ],
        }

    finally:
        db.close()


# --------------------------------------------------
# Search documents with pagination
# Keep this route before /{document_id}.
# --------------------------------------------------

@app.get("/api/documents/search", dependencies=[Depends(require_api_key)])
def search_documents(
    request: Request,
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    keyword = q.strip()

    if not keyword:
        raise HTTPException(
            status_code=422,
            detail="Search keyword cannot be empty.",
        )

    db = SessionLocal()

    try:
        # Escape SQL LIKE wildcard characters so they are treated
        # as literal search characters rather than wildcards.
        escaped_keyword = (
            keyword
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )

        search_pattern = f"%{escaped_keyword}%"

        query = (
            db.query(models.Document)
            .filter(
                or_(
                    models.Document.filename.ilike(
                        search_pattern,
                        escape="\\",
                    ),
                    models.Document.extracted_text.ilike(
                        search_pattern,
                        escape="\\",
                    ),
                    models.Document.invoice_data.ilike(
                        search_pattern,
                        escape="\\",
                    ),
                )
            )
        )
        # Bearer users can search only their own documents.
        if getattr(request.state, "auth_method", None) == "bearer":
            query = query.filter(
                models.Document.owner_id == request.state.user_id
            )
        total_results = query.count()

        documents = (
            query
            .order_by(
                models.Document.uploaded_at.desc(),
                models.Document.document_id.asc(),
            )
            .offset(offset)
            .limit(limit)
            .all()
        )

        results = []

        for document in documents:
            extracted_text = document.extracted_text
            matched_text = None

            if (
                extracted_text
                and keyword.casefold() in extracted_text.casefold()
            ):
                matched_text = extracted_text

            results.append({
                **document_to_dict(document),
                "matched_text": matched_text,
                "invoice": get_invoice_data(document),
            })

        return {
            "query": keyword,
            "total_results": total_results,
            "limit": limit,
            "offset": offset,
            "results": results,
        }

    finally:
        db.close()


# --------------------------------------------------
# Download original document
# --------------------------------------------------

@app.get("/api/documents/{document_id}/download", dependencies=[Depends(require_api_key)])
def download_document(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)
        file_path = get_file_path(document)

        return FileResponse(
            path=str(file_path),
            filename=Path(document.filename).name,
            media_type="application/octet-stream",
            headers={
                "X-Content-Type-Options": "nosniff",
            },
        )

    finally:
        db.close()


# --------------------------------------------------
# Preview original document in browser
# Supports PDF and image files.
# --------------------------------------------------

@app.get("/api/documents/{document_id}/preview", dependencies=[Depends(require_api_key)])
def preview_document(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)
        file_path = get_file_path(document)

        extension = Path(document.stored_filename).suffix.lower()

        content_types = {
            ".pdf": "application/pdf",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".tif": "image/tiff",
            ".tiff": "image/tiff",
        }

        media_type = content_types.get(extension)

        if media_type is None:
            raise HTTPException(
                status_code=415,
                detail="Preview is not supported for this file type.",
            )

        return FileResponse(
            path=str(file_path),
            media_type=media_type,
            filename=Path(document.filename).name,
            content_disposition_type="inline",
            headers={
                "X-Content-Type-Options": "nosniff",
            },
        )

    finally:
        db.close()


# --------------------------------------------------
# Get one document
# --------------------------------------------------

@app.get("/api/documents/{document_id}", dependencies=[Depends(require_api_key)])
def get_document_details(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)

        result = document_to_dict(document)
        result["extracted_text"] = document.extracted_text
        result["invoice"] = get_invoice_data(document)

        return result

    finally:
        db.close()


# --------------------------------------------------
# Update document filename
# Original stored file and extracted data are preserved.
# --------------------------------------------------

@app.patch("/api/documents/{document_id}", dependencies=[Depends(require_api_key)])
def update_document(
    document_id: str,
    payload: DocumentUpdateRequest,
    request: Request,
):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)

        new_filename = payload.filename
        new_extension = Path(new_filename).suffix.lower()

        if new_extension != document.file_type.lower():
            raise HTTPException(
                status_code=422,
                detail=(
                    "Filename extension must match "
                    "the document's file type."
                ),
            )

        document.filename = new_filename

        db.commit()
        db.refresh(document)

        return {
            "message": "Document filename updated successfully.",
            "document": document_to_dict(document),
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not update the document.",
        )

    finally:
        db.close()


# --------------------------------------------------
# Delete a document
# --------------------------------------------------

@app.delete("/api/documents/{document_id}", dependencies=[Depends(require_api_key)])
def delete_document(document_id: str, request: Request):
    db = SessionLocal()
    file_path = None

    try:
        document = get_document(document_id, db, request)
        stored_filename = document.stored_filename

        if (
            stored_filename
            and Path(stored_filename).name == stored_filename
            and "/" not in stored_filename
            and "\\" not in stored_filename
        ):
            upload_root = UPLOAD_DIR.resolve()
            candidate = (upload_root / stored_filename).resolve()

            if candidate.parent == upload_root:
                file_path = candidate

        db.delete(document)
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not delete the document.",
        )

    finally:
        db.close()

    try:
        if file_path is not None and file_path.is_file():
            file_path.unlink()
        file_deleted = True
    except OSError:
        file_deleted = False

    if not file_deleted:
        return {
            "message": "Document record deleted, but the file could not be removed.",
            "document_id": document_id,
            "file_deleted": False,
        }

    return {
        "message": "Document deleted successfully.",
        "document_id": document_id,
        "file_deleted": True,
    }


# --------------------------------------------------
# CSV extraction
# --------------------------------------------------

@app.get("/api/documents/{document_id}/extract", dependencies=[Depends(require_api_key)])
def extract_csv_document(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)

        if document.file_type != ".csv":
            raise HTTPException(
                status_code=400,
                detail="This endpoint supports CSV files only.",
            )

        file_path = get_file_path(document)
        result = extract_csv(str(file_path))

        if "error" in result:
            raise HTTPException(
                status_code=422,
                detail=result["error"],
            )

        extracted_text = result.get("text", "")

        if isinstance(extracted_text, str) and extracted_text.strip():
            save_extraction(document, extracted_text, db)

        return {
            "document_id": document_id,
            "status": (
                "extracted"
                if document.status == "extracted"
                else "processed"
            ),
            "result": result,
        }

    finally:
        db.close()


# --------------------------------------------------
# Excel extraction
# --------------------------------------------------

@app.get("/api/documents/{document_id}/extract-excel", dependencies=[Depends(require_api_key)])
def extract_excel_document(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)

        if document.file_type not in {".xlsx", ".xls"}:
            raise HTTPException(
                status_code=400,
                detail="This endpoint supports Excel files only.",
            )

        file_path = get_file_path(document)
        result = extract_excel(str(file_path))

        if "error" in result:
            raise HTTPException(
                status_code=422,
                detail=result["error"],
            )

        extracted_text = result.get("text", "")

        if isinstance(extracted_text, str) and extracted_text.strip():
            save_extraction(document, extracted_text, db)

        return {
            "document_id": document_id,
            "status": (
                "extracted"
                if document.status == "extracted"
                else "processed"
            ),
            "result": result,
        }

    finally:
        db.close()


# --------------------------------------------------
# PDF extraction
# --------------------------------------------------

@app.get("/api/documents/{document_id}/extract-pdf", dependencies=[Depends(require_api_key)])
def extract_pdf_document(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)

        if document.file_type != ".pdf":
            raise HTTPException(
                status_code=400,
                detail="This endpoint supports PDF files only.",
            )

        file_path = get_file_path(document)
        result = extract_pdf(str(file_path))

        if "error" in result:
            raise HTTPException(
                status_code=422,
                detail=result["error"],
            )

        extracted_text = result.get("text", "")

        if not extracted_text or not extracted_text.strip():
            raise HTTPException(
                status_code=422,
                detail="No text could be extracted from this PDF.",
            )

        save_extraction(document, extracted_text, db)

        return {
            "document_id": document_id,
            "status": "extracted",
            "result": result,
        }

    finally:
        db.close()


# --------------------------------------------------
# Image OCR
# --------------------------------------------------

@app.get("/api/documents/{document_id}/extract-image", dependencies=[Depends(require_api_key)])
def extract_image_document(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)

        if document.file_type not in IMAGE_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail="This endpoint supports image files only.",
            )

        file_path = get_file_path(document)
        result = extract_image(str(file_path))

        if "error" in result:
            raise HTTPException(
                status_code=422,
                detail=result["error"],
            )

        extracted_text = result.get("text", "")

        if not extracted_text or not extracted_text.strip():
            raise HTTPException(
                status_code=422,
                detail="No text could be extracted from this image.",
            )

        save_extraction(document, extracted_text, db)

        return {
            "document_id": document_id,
            "status": "extracted",
            "result": result,
        }

    finally:
        db.close()


# --------------------------------------------------
# Invoice field extraction
# --------------------------------------------------


# --------------------------------------------------
# Invoice field extraction
# --------------------------------------------------

@app.get("/api/documents/{document_id}/extract-invoice", dependencies=[Depends(require_api_key)])
def extract_invoice_document(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)

        if (
            document.file_type != ".pdf"
            and document.file_type not in IMAGE_EXTENSIONS
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Invoice extraction currently supports "
                    "PDF and image files."
                ),
            )

        file_path = get_file_path(document)

        if document.file_type == ".pdf":
            result = extract_pdf(str(file_path))
        else:
            result = extract_image(str(file_path))

        if "error" in result:
            raise HTTPException(
                status_code=422,
                detail=result["error"],
            )

        extracted_text = result.get("text", "")

        if not extracted_text or not extracted_text.strip():
            raise HTTPException(
                status_code=422,
                detail="No text could be extracted from this document.",
            )

        # Extract invoice fields and validate them.
        invoice = extract_invoice_fields(extracted_text)
        validation = validate_invoice(invoice)


        invoice_number = str(
            invoice.get("invoice_number") or ""
        ).strip().casefold()

        supplier = str(
            invoice.get("supplier") or ""
        ).strip().casefold()


        if invoice_number and supplier:
            existing_query = (
                db.query(models.Document)
                .filter(
                    models.Document.document_id != document_id,
                    models.Document.invoice_data.isnot(None),
                )
            )

            if getattr(request.state, "auth_method", None) == "bearer":
                existing_query = existing_query.filter(
                    models.Document.owner_id == request.state.user_id
                )

            existing_documents = existing_query.all()


            for existing_document in existing_documents:
                try:
                    existing_invoice = json.loads(
                        existing_document.invoice_data
                    )
                except (json.JSONDecodeError, TypeError):
                    continue

                if not isinstance(existing_invoice, dict):
                    continue

                existing_invoice_number = str(
                    existing_invoice.get("invoice_number") or ""
                ).strip().casefold()

                existing_supplier = str(
                    existing_invoice.get("supplier") or ""
                ).strip().casefold()

                if (
                    invoice_number == existing_invoice_number
                    and supplier == existing_supplier
                ):
                    validation["warnings"].append(
                        "Potential duplicate invoice detected. "
                        f"Matching document: {existing_document.filename} "
                        f"(ID: {existing_document.document_id})."
                    )

                    validation["is_valid"] = False
                    validation["requires_manual_review"] = True
                    break
# Check for a possible duplicate invoice.
        # Save extracted information after duplicate checking.
        save_extraction(
            document,
            extracted_text,
            db,
            invoice=invoice,
        )

        return {
            "document_id": document_id,
            "status": "extracted",
            "extracted_text": extracted_text,
            "invoice": invoice,
            "validation": validation,
        }

    finally:
        db.close()

# --------------------------------------------------
# Manual Invoice Correction API
# --------------------------------------------------


# --------------------------------------------------
# Invoice Review, Correction and History APIs
# --------------------------------------------------

@app.put("/api/documents/{document_id}/invoice", dependencies=[Depends(require_api_key)])
def correct_invoice(
    document_id: str,
    payload: InvoiceCorrectionRequest,
    request: Request,
):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)

        old_invoice = get_invoice_data(document)
        invoice = payload.model_dump()

        # Clean text fields.
        for field in (
            "invoice_number",
            "supplier",
            "date",
            "currency",
        ):
            value = invoice.get(field)
            if isinstance(value, str):
                invoice[field] = value.strip()

        # Validate corrected invoice.
        validation = validate_invoice(invoice)

        # Detect duplicate invoice number and supplier.
        invoice_number = invoice.get("invoice_number")
        supplier = invoice.get("supplier")

        if (
            isinstance(invoice_number, str)
            and invoice_number.strip()
            and isinstance(supplier, str)
            and supplier.strip()
        ):
            other_documents_query = (
                db.query(models.Document)
                .filter(
                    models.Document.document_id != document_id,
                    models.Document.invoice_data.isnot(None),
                )
            )

            # Bearer users can compare invoices only with their own documents.
            if getattr(request.state, "auth_method", None) == "bearer":
                other_documents_query = other_documents_query.filter(
                    models.Document.owner_id == request.state.user_id
                )

            other_documents = other_documents_query.all()

            for other in other_documents:
                try:
                    other_invoice = json.loads(other.invoice_data)
                except (json.JSONDecodeError, TypeError):
                    continue

                if not isinstance(other_invoice, dict):
                    continue

                other_number = other_invoice.get("invoice_number")
                other_supplier = other_invoice.get("supplier")

                if (
                    isinstance(other_number, str)
                    and isinstance(other_supplier, str)
                    and other_number.strip().casefold() == invoice_number.strip().casefold()
                    and other_supplier.strip().casefold() == supplier.strip().casefold()
                ):
                    warning = (
                        "Potential duplicate invoice detected "
                        "for this invoice number and supplier."
                    )

                    if warning not in validation["warnings"]:
                        validation["warnings"].append(warning)

                    validation["is_valid"] = False
                    validation["requires_manual_review"] = True
                    break

        # Determine review status.
        review_status = (
            "Validated"
            if validation["is_valid"]
            and not validation["requires_manual_review"]
            else "Needs Correction"
        )

        # Find changed fields.
        old_data = (
            old_invoice
            if isinstance(old_invoice, dict)
            else {}
        )

        changed_fields = sorted(
            key
            for key in set(old_data) | set(invoice)
            if old_data.get(key) != invoice.get(key)
        )

        now = datetime.now(timezone.utc)

        # Save corrected invoice.
        document.invoice_data = json.dumps(
            invoice,
            ensure_ascii=False,
        )
        document.status = "extracted"

        # Create or update review record.
        review = (
            db.query(models.InvoiceReview)
            .filter_by(document_id=document_id)
            .first()
        )

        if review is None:
            review = models.InvoiceReview(
                document_id=document_id,
                status=review_status,
                validation_data=json.dumps(
                    validation,
                    ensure_ascii=False,
                ),
                updated_by="system",
                updated_at=now,
            )
            db.add(review)
        else:
            review.status = review_status
            review.validation_data = json.dumps(
                validation,
                ensure_ascii=False,
            )
            review.updated_by = "system"
            review.updated_at = now

        # Save correction history if data changed.
        if changed_fields:
            history = models.InvoiceCorrectionHistory(
                document_id=document_id,
                old_invoice_data=(
                    json.dumps(
                        old_invoice,
                        ensure_ascii=False,
                    )
                    if old_invoice is not None
                    else None
                ),
                new_invoice_data=json.dumps(
                    invoice,
                    ensure_ascii=False,
                ),
                changed_fields=json.dumps(
                    changed_fields,
                    ensure_ascii=False,
                ),
                changed_by="system",
                changed_at=now,
            )
            db.add(history)

        db.commit()
        db.refresh(document)

        return {
            "document_id": document.document_id,
            "status": document.status,
            "message": "Invoice correction saved successfully.",
            "invoice": invoice,
            "validation": validation,
            "review_status": review_status,
            "changed_fields": changed_fields,
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# --------------------------------------------------
# Get invoice review details
# --------------------------------------------------

@app.get("/api/documents/{document_id}/invoice/review", dependencies=[Depends(require_api_key)])
def get_invoice_review(document_id: str, request: Request):
    db = SessionLocal()

    try:
        document = get_document(document_id, db, request)
        invoice = get_invoice_data(document)

        if not isinstance(invoice, dict):
            raise HTTPException(
                status_code=404,
                detail="Invoice data has not been extracted yet.",
            )

        review = (
            db.query(models.InvoiceReview)
            .filter_by(document_id=document_id)
            .first()
        )

        validation = validate_invoice(invoice)

        if review and review.validation_data:
            try:
                validation = json.loads(review.validation_data)
            except (json.JSONDecodeError, TypeError):
                pass

        return {
            "document_id": document_id,
            "invoice": invoice,
            "validation": validation,
            "review_status": (
                review.status
                if review
                else "Pending Review"
            ),
            "updated_by": (
                review.updated_by
                if review
                else None
            ),
            "updated_at": (
                review.updated_at.isoformat()
                if review and review.updated_at
                else None
            ),
        }

    finally:
        db.close()


# --------------------------------------------------
# Get invoice correction history
# --------------------------------------------------

@app.get("/api/documents/{document_id}/invoice/history", dependencies=[Depends(require_api_key)])
def get_invoice_correction_history(document_id: str, request: Request):
    db = SessionLocal()

    try:
        get_document(document_id, db, request)

        records = (
            db.query(models.InvoiceCorrectionHistory)
            .filter_by(document_id=document_id)
            .order_by(
                models.InvoiceCorrectionHistory.id.desc()
            )
            .all()
        )

        history_items = []

        for record in records:
            history_items.append({
                "id": record.id,
                "old_invoice": (
                    json.loads(record.old_invoice_data)
                    if record.old_invoice_data
                    else None
                ),
                "new_invoice": json.loads(
                    record.new_invoice_data
                ),
                "changed_fields": json.loads(
                    record.changed_fields
                ),
                "changed_by": record.changed_by,
                "changed_at": record.changed_at.isoformat(),
            })

        return {
            "document_id": document_id,
            "history": history_items,
        }

    finally:
        db.close()
