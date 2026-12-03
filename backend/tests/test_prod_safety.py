"""Production safety: no API docs, no internal error details, no start-up with default secrets."""
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from conftest import API

BACKEND = Path(__file__).resolve().parents[1]
STRONG = "x" * 48


def _boot_prod(**env: str) -> subprocess.CompletedProcess:
    """Import the app in a fresh process with ENVIRONMENT=prod and print which docs routes exist."""
    e = {**os.environ, "ENVIRONMENT": "prod", "JWT_SECRET": STRONG,
         "DATABASE_URL": "postgresql+psycopg://gymos:strong-db-pass@localhost:5432/gymos_test",
         "CORS_ORIGINS": "https://app.example.com", **env}
    code = ("from app.main import app; from fastapi.testclient import TestClient; c = TestClient(app); "
            "print([c.get(p).status_code for p in ('/docs', '/redoc', '/openapi.json')])")
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=e, capture_output=True, text=True,
                          timeout=60)


def test_prod_hides_docs_and_schema():
    r = _boot_prod()
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith("[404, 404, 404]")


def test_prod_refuses_default_jwt_secret():
    r = _boot_prod(JWT_SECRET="dev-only-insecure-secret-change-me-0000")
    assert r.returncode != 0 and "JWT_SECRET" in r.stderr


def test_prod_refuses_default_db_password():
    r = _boot_prod(DATABASE_URL="postgresql+psycopg://gymos:gymos@db:5432/gymos")
    assert r.returncode != 0 and "database password" in r.stderr


def test_validation_errors_do_not_echo_submitted_values(client):
    r = client.post(f"{API}/auth/login", json={"email": "not-an-email", "password": 12345678901})
    assert r.status_code == 422
    body = r.text
    assert "12345678901" not in body and "not-an-email" not in body
    assert all(set(e) <= {"type", "loc", "msg"} for e in r.json()["detail"])


def test_unexpected_error_is_generic():
    @app.get("/__boom_test")
    def boom():
        raise RuntimeError("SELECT secret FROM users -- internal detail")

    try:
        c = TestClient(app, raise_server_exceptions=False)
        r = c.get("/__boom_test")
        assert r.status_code == 500
        assert "SELECT" not in r.text and "Traceback" not in r.text and "RuntimeError" not in r.text
        assert r.json()["detail"] == "Something went wrong. Please try again." and r.json()["ref"]
    finally:
        app.router.routes[:] = [rt for rt in app.router.routes if getattr(rt, "path", "") != "/__boom_test"]
