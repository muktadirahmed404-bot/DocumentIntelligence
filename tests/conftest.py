
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["DOCUMENT_INTELLIGENCE_API_KEY"] = "test-api-key"
os.environ["DOCUMENT_INTELLIGENCE_JWT_SECRET"] = (
    "test-only-secret-key-for-document-intelligence-tests"
)

import main
from app.database import Base


@pytest.fixture(scope="session", autouse=True)
def use_test_database():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    TestSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine,
    )

    Base.metadata.create_all(bind=test_engine)

    original_session_local = main.SessionLocal
    main.SessionLocal = TestSessionLocal

    yield

    main.SessionLocal = original_session_local
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()
