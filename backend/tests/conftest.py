import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main


@pytest.fixture
def client(monkeypatch, tmp_path):
    # Exercise the loopback-only middleware with the same authority used by Compose.
    monkeypatch.delenv("API_KEY", raising=False)
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_upload_dir = tmp_path / "uploads"
    test_upload_dir.mkdir(parents=True)

    monkeypatch.setattr(main, "engine", test_engine)
    monkeypatch.setattr(main, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(main, "UPLOAD_DIR", test_upload_dir)
    main.app.dependency_overrides[main.get_db] = override_get_db

    try:
        with TestClient(main.app, base_url="http://127.0.0.1:8000") as test_client:
            yield test_client
    finally:
        main.app.dependency_overrides.clear()
        test_engine.dispose()
