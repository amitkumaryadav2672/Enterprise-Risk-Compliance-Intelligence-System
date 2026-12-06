import os
from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Override DB URL before importing app modules so unit tests run isolated from prod/dev DB.
TEST_DB_PATH = BACKEND_ROOT / "tests" / "test_eris.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-suite-secret-key-for-hmac-signing-only"

from app.config import get_settings  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.auth_service import clear_rate_limit_cache  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path):
    """Create an isolated TestClient with a temporary SQLite DB and upload directory."""
    clear_rate_limit_cache()
    get_settings.cache_clear()
    settings = get_settings()
    settings.upload_dir = str(tmp_path / "uploads")

    db_file = tmp_path / "test.db"
    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    test_engine.dispose()
    clear_rate_limit_cache()
    get_settings.cache_clear()


def register_and_get_headers(
    client: TestClient,
    name: str = "Test Consultant",
    email: str = "tester@example.com",
    password: str = "StrongPass@123",
) -> tuple[dict[str, str], dict]:
    """Helper to register a user and return Bearer Authorization headers + response JSON."""
    res = client.post(
        "/api/v1/auth/register",
        json={
            "name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body


def create_privileged_headers(
    client: TestClient,
    *,
    name: str,
    email: str,
    role: str,
) -> tuple[dict[str, str], int]:
    """Create a user directly in the isolated test DB with a specific RBAC role."""
    from app.models import User
    from app.services.auth_service import create_access_token

    db_gen = client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        user = User(
            name=name,
            email=email,
            password_hash="not-used-directly",
            role=role,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user)
        return {"Authorization": f"Bearer {token}"}, user.id
    finally:
        db.close()
