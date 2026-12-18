
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Integer, nullable=False, default=1)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class Document(Base):
    __tablename__ = "documents"

    document_id = Column(String(36), primary_key=True, index=True)
    owner_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=False)
    file_size = Column(Integer, nullable=False)
    status = Column(String(50), nullable=False, default="uploaded")

    extracted_text = Column(Text, nullable=True)
    invoice_data = Column(Text, nullable=True)

    uploaded_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class InvoiceReview(Base):
    __tablename__ = "invoice_reviews"

    document_id = Column(
        String(36),
        ForeignKey("documents.document_id"),
        primary_key=True,
    )
    status = Column(
        String(30),
        nullable=False,
        default="Pending Review",
    )
    validation_data = Column(Text, nullable=True)
    updated_by = Column(String(255), nullable=False, default="system")
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class InvoiceCorrectionHistory(Base):
    __tablename__ = "invoice_correction_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(
        String(36),
        ForeignKey("documents.document_id"),
        nullable=False,
        index=True,
    )
    old_invoice_data = Column(Text, nullable=True)
    new_invoice_data = Column(Text, nullable=False)
    changed_fields = Column(Text, nullable=False)
    changed_by = Column(String(255), nullable=False, default="system")
    changed_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
