import time
import fitz
from app.models import User
from app.services.auth_service import create_access_token
from tests.conftest import register_and_get_headers


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(64, 64, 520, 720), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_signup_validation_and_duplicate_email(client):
    weak = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Weak User",
            "email": "weak@example.com",
            "password": "password",
            "confirm_password": "password",
        },
    )
    assert weak.status_code == 422

    mismatch = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Mismatch User",
            "email": "mismatch@example.com",
            "password": "StrongPass@123",
            "confirm_password": "DifferentPass@123",
        },
    )
    assert mismatch.status_code == 422

    headers, reg_body = register_and_get_headers(client, name="Ada Consultant", email="ada@example.com")
    assert "password_hash" not in reg_body["user"]
    assert "password" not in reg_body["user"]

    dup = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Ada Duplicate",
            "email": "ada@example.com",
            "password": "StrongPass@123",
            "confirm_password": "StrongPass@123",
        },
    )
    assert dup.status_code == 409

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"


def test_login_security_cookies_csrf_and_lockout(client):
    register_and_get_headers(client, name="Secure User", email="sec@example.com")

    # Wrong password -> generic 401
    for _ in range(5):
        bad = client.post(
            "/api/v1/auth/login",
            json={"email": "sec@example.com", "password": "WrongPassword!1"},
        )
        assert bad.status_code == 401
        assert bad.json()["detail"] == "Invalid email or password."

    # 6th attempt triggers brute-force rate limit (429)
    locked = client.post(
        "/api/v1/auth/login",
        json={"email": "sec@example.com", "password": "StrongPass@123"},
    )
    assert locked.status_code == 429


def test_cookie_csrf_protection_and_expired_token(client):
    _, body = register_and_get_headers(client, name="Cookie User", email="cookie@example.com")
    csrf_token = body["csrf_token"]

    # Cookie-authenticated state change WITHOUT X-CSRF-Token must fail with 403
    no_csrf = client.patch("/api/v1/auth/me", json={"name": "Updated Name"})
    assert no_csrf.status_code == 403

    # With matching X-CSRF-Token succeeds
    with_csrf = client.patch(
        "/api/v1/auth/me",
        headers={"X-CSRF-Token": csrf_token},
        json={"name": "Updated Name"},
    )
    assert with_csrf.status_code == 200
    assert with_csrf.json()["name"] == "Updated Name"

    # Expired token must fail with 401
    expired_token, _ = create_access_token(
        User(id=body["user"]["id"], email="cookie@example.com", role="consultant"),
        ttl_seconds=-10,
    )
    expired_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired_resp.status_code == 401


def test_logout_revokes_bearer_token_and_gemini_uses_header_auth(client, monkeypatch):
    headers, _ = register_and_get_headers(client, name="Revoke User", email="revoke@example.com")
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    out = client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200

    # Same Bearer token must be rejected once logged out (DB-backed JTI revocation)
    after_logout = client.get("/api/v1/auth/me", headers=headers)
    assert after_logout.status_code == 401
    assert "revoked" in after_logout.json()["detail"].lower()

    # Verify Gemini client sends API key via x-goog-api-key header, never in URL query params
    captured = {}

    class DummyResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        return DummyResp()

    from app.config import get_settings
    from app.services import gemini_client

    settings = get_settings()
    old_key = settings.gemini_api_key
    settings.gemini_api_key = "secret-test-gemini-key"
    monkeypatch.setattr(gemini_client.httpx, "post", fake_post)
    try:
        res = gemini_client.generate_content("sys", "user")
    finally:
        settings.gemini_api_key = old_key

    assert res == "ok"
    assert "key=" not in captured["url"]
    assert captured["headers"]["x-goog-api-key"] == "secret-test-gemini-key"


def test_cross_user_isolation_and_inherent_residual_risk_workflow(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.embedding_service.embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [[0.9, 0.1, 0.0] for _ in texts],
    )
    monkeypatch.setattr(
        "app.services.embedding_service.embed_text",
        lambda query, task_type="RETRIEVAL_QUERY": [0.9, 0.1, 0.0],
    )
    monkeypatch.setattr(
        "app.services.rag_service.generate_content",
        lambda system_prompt, user_prompt, temperature=0.1: (
            "IT manages permissions without periodic reviews [employee_policy.pdf, Page 1]."
        ),
    )
    monkeypatch.setattr(
        "app.services.risk_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Access control gaps identified.",
            "findings": [
                {
                    "risk_category": "Data Security",
                    "risk_description": "Employee records may be accessed without periodic review.",
                    "evidence": "Employee information can be accessed by authorised staff.",
                    "control_gaps": [
                        {"gap_description": "No quarterly access review defined.", "is_confirmed": True}
                    ],
                    "recommendations": [
                        {"recommendation": "Implement RBAC and quarterly reviews.", "priority": "high"}
                    ],
                    "likelihood": 4,
                    "impact": 4,
                    "confidence": "high",
                }
            ],
        },
    )

    headers_a, _ = register_and_get_headers(client, name="User A", email="usera@example.com")
    # Clear cookies on TestClient before registering User B so Bearer header drives identity cleanly
    client.cookies.clear()
    headers_b, _ = register_and_get_headers(client, name="User B", email="userb@example.com")
    client.cookies.clear()

    pdf_bytes = _make_pdf(
        "Employee information can be accessed by authorised staff. "
        "Access permissions are managed by the IT department."
    )
    upload = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("employee_policy.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201
    doc_id = upload.json()["id"]

    # User B cannot access, query, analyze, or delete User A's document
    assert client.get(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 403
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 403
    assert (
        client.post(f"/api/v1/risks/analyze/{doc_id}", headers=headers_b).status_code == 403
    )
    assert (
        client.post(
            "/api/v1/rag/ask",
            headers=headers_b,
            json={"question": "Access risks?", "document_id": doc_id},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/documents", headers=headers_b).json() == []

    # User A queries RAG (PDF-only + follow-up support)
    rag_resp = client.post(
        "/api/v1/rag/ask",
        headers=headers_a,
        json={"question": "What are the access risks?", "document_id": doc_id, "top_k": 3},
    )
    assert rag_resp.status_code == 200
    assert len(rag_resp.json()["sources"]) == 1

    followup_resp = client.post(
        "/api/v1/rag/ask",
        headers=headers_a,
        json={
            "question": "Explain that simply",
            "document_id": doc_id,
            "history": [
                {"role": "user", "content": "What are the access risks?"},
                {"role": "assistant", "content": rag_resp.json()["answer"]},
            ],
            "top_k": 3,
        },
    )
    assert followup_resp.status_code == 200
    assert len(followup_resp.json()["sources"]) == 1

    # Low-similarity out-of-scope query returns exact PDF-only fallback message
    monkeypatch.setattr(
        "app.services.embedding_service.embed_text",
        lambda query, task_type="RETRIEVAL_QUERY": [0.0, 0.0, 1.0],
    )
    oos_resp = client.post(
        "/api/v1/rag/ask",
        headers=headers_a,
        json={
            "question": "Who is the current Prime Minister of India?",
            "document_id": doc_id,
            "top_k": 3,
        },
    )
    assert oos_resp.status_code == 200
    assert (
        oos_resp.json()["answer"]
        == "I could not find this information in the uploaded PDF. Please ask a question related to the document's content."
    )
    assert oos_resp.json()["sources"] == []

    # Check Inherent vs Residual Risk enforcement
    risks = client.get(f"/api/v1/risks?document_id={doc_id}", headers=headers_a).json()
    assert len(risks) == 1
    assessment = risks[0]
    assert assessment["inherent_score"] == 16
    assert assessment["inherent_level"] == "High"
    assert assessment["control_effectiveness"] == "not_evaluated"
    assert assessment["residual_score"] is None

    # Cannot compute residual risk before evaluating control effectiveness
    blocked_res = client.patch(
        f"/api/v1/risks/{assessment['id']}",
        headers=headers_a,
        json={"residual_likelihood": 2, "residual_impact": 3},
    )
    assert blocked_res.status_code == 400

    # Evaluate control effectiveness + calculate residual risk
    review_resp = client.patch(
        f"/api/v1/risks/{assessment['id']}",
        headers=headers_a,
        json={
            "status": "approved",
            "control_effectiveness": "partially_effective",
            "residual_likelihood": 2,
            "residual_impact": 3,
            "reviewer_notes": "RBAC added; monitoring pending.",
        },
    )
    assert review_resp.status_code == 200
    reviewed = review_resp.json()
    assert reviewed["inherent_score"] == 16
    assert reviewed["inherent_level"] == "High"
    assert reviewed["residual_score"] == 6
    assert reviewed["residual_level"] == "Medium"
    assert reviewed["status"] == "approved"

    # Reports isolated per user
    rep_b = client.get("/api/v1/reports/summary", headers=headers_b).json()
    assert rep_b["total_documents"] == 0
    rep_a = client.get("/api/v1/reports/summary", headers=headers_a).json()
    assert rep_a["total_documents"] == 1
    assert rep_a["total_assessments"] == 1
    assert rep_a["by_risk_level"]["Medium"] == 1

    md_resp = client.get("/api/v1/reports/export/markdown", headers=headers_a)
    assert md_resp.status_code == 200
    assert "Inherent Risk" in md_resp.text
    assert "Residual: Medium (6/25)" in md_resp.text


def test_pgvector_cosine_distance_compiles_for_postgresql():
    from sqlalchemy import select
    from sqlalchemy.dialects import postgresql
    from app.models import DocumentChunk

    expr = DocumentChunk.embedding.cosine_distance([0.1] * 768)
    sql_str = str(select(expr).compile(dialect=postgresql.dialect()))
    assert "<=>" in sql_str
    assert "VECTOR(768)" in sql_str


def test_unhandled_500_preserves_cors_headers():
    from fastapi.testclient import TestClient
    from app.main import create_app

    test_app = create_app()
    test_app.add_api_route("/_test_boom", lambda: 1 / 0)
    local_client = TestClient(test_app, raise_server_exceptions=False)
    resp = local_client.get(
        "/_test_boom",
        headers={"Origin": "https://enterprise-risk-compliance-intellig.vercel.app"},
    )
    assert resp.status_code == 500
    assert resp.headers.get("access-control-allow-origin") == (
        "https://enterprise-risk-compliance-intellig.vercel.app"
    )
