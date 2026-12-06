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


def test_phase2_enterprise_risk_categories_evidence_process_mapping_and_migrations(client, monkeypatch):
    from sqlalchemy import select
    from app.database import SessionLocal
    from app.models import RiskCategoryRecord, SchemaMigration

    monkeypatch.setattr(
        "app.services.embedding_service.embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [[0.8, 0.2, 0.0] for _ in texts],
    )
    monkeypatch.setattr(
        "app.services.risk_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Technology and AI governance gaps identified.",
            "findings": [
                {
                    "risk_title": "Unpatched Legacy Endpoint Risk",
                    "risk_category": "Technology Risk",
                    "risk_description": "Cloud laptops lack enforced patch SLAs and MFA.",
                    "evidence": "Employees may connect to company cloud apps without VPN.",
                    "potential_business_impact": "Unauthorized access to corporate cloud systems.",
                    "suggested_mitigation": "Enforce MFA and device compliance checks.",
                    "control_gaps": [
                        {
                            "gap_description": "Patch SLA is not mentioned in the policy.",
                            "gap_classification": "not_mentioned_in_policy",
                            "is_confirmed": False,
                        },
                        {
                            "gap_description": "AI tried to mark operating effectiveness verified.",
                            "gap_classification": "verified_effective",
                            "is_confirmed": True,
                        },
                    ],
                    "recommendations": [
                        {"recommendation": "Enable conditional access MFA.", "priority": "high"}
                    ],
                    "likelihood": 4,
                    "impact": 4,
                    "confidence": "high",
                },
                {
                    "risk_title": "AI Model Fairness Review Missing",
                    "risk_category": "AI and Model",
                    "risk_description": "Credit scoring ML model deployed without bias validation.",
                    "supporting_page_number": 1,
                    "evidence": "Automated ML decisions run without fairness audits.",
                    "potential_business_impact": "Discriminatory model outputs and regulatory exposure.",
                    "suggested_mitigation": "Establish pre-release bias and explainability checks.",
                    "control_gaps": [
                        {
                            "gap_description": "Periodic review lacks owner and frequency.",
                            "gap_classification": "incomplete_control",
                            "is_confirmed": True,
                        }
                    ],
                    "recommendations": [
                        {"recommendation": "Run fairness evaluation before release.", "priority": "critical"}
                    ],
                    "likelihood": 3,
                    "impact": 5,
                    "confidence": "medium",
                },
            ],
        },
    )

    headers, _ = register_and_get_headers(client, email="phase2@example.com")
    pdf_bytes = _make_pdf(
        "Employees may connect to company cloud apps without VPN. "
        "Automated ML decisions run without fairness audits."
    )
    up = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers,
        files={"file": ("tech_ai_policy.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    res = client.post(f"/api/v1/risks/analyze/{doc_id}", headers=headers, json={})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["findings_created"] == 2

    by_cat = {item["risk_category"]: item for item in body["assessments"]}
    assert "Technology" in by_cat
    assert "AI and Model" in by_cat

    tech = by_cat["Technology"]
    assert tech["risk_category_display"] == "Technology Risk"
    assert tech["risk_title"] == "Unpatched Legacy Endpoint Risk"
    assert tech["supporting_page_number"] == 1
    assert tech["process_name"] == "Enterprise IT & Infrastructure"
    assert tech["process_domain"] == "Technology"
    assert tech["treatment_status"] == "not_started"
    assert tech["created_by"] is not None
    assert tech["potential_business_impact"] == "Unauthorized access to corporate cloud systems."
    assert tech["suggested_mitigation"] == "Enforce MFA and device compliance checks."
    gap_classes = {g["gap_classification"] for g in tech["control_gaps"]}
    assert "not_mentioned_in_policy" in gap_classes
    # AI must never unilaterally certify verified operating effectiveness.
    assert "verified_effective" not in gap_classes
    assert "incomplete_control_documentation" in gap_classes

    ai_risk = by_cat["AI and Model"]
    assert ai_risk["process_name"] == "AI & Model Lifecycle Governance"
    assert ai_risk["process_domain"] == "AI and Model"
    assert ai_risk["control_gaps"][0]["gap_classification"] == "incomplete_control_documentation"

    # Treatment status + residual calculation method check
    treat_res = client.patch(
        f"/api/v1/risks/{tech['id']}",
        headers=headers,
        json={
            "status": "draft",
            "treatment_status": "in_progress",
            "treatment_owner": "SecOps Lead",
            "treatment_plan": "Deploy MDM patch SLA enforcement",
            "target_date": "2027-01-15",
            "control_effectiveness": "effective",
            "residual_likelihood": 2,
            "residual_impact": 3,
        },
    )
    assert treat_res.status_code == 200
    treated = treat_res.json()
    assert treated["status"] == "draft"
    assert treated["treatment_status"] == "in_progress"
    assert treated["residual_score"] == 6
    assert treated["residual_calculation_method"] == "documented_effectiveness_reduction"

    # Verify treatment audit event persisted via HTTP endpoint
    audit_res = client.get("/api/v1/audit-logs?action=RISK_TREATMENT_UPDATED", headers=headers)
    assert audit_res.status_code == 200
    treat_logs = audit_res.json()
    assert len(treat_logs) >= 1
    assert treat_logs[0]["outcome"] == "success"
    assert treat_logs[0]["metadata_json"]["treatment_status"] == "in_progress"

    # Verify versioned migrations, 7 categories, and audit metadata redaction
    from app.services.audit_service import sanitize_audit_metadata

    sanitized = sanitize_audit_metadata({"password": "secret", "api_key": "xyz", "note": "ok"})
    assert sanitized == {"password": "[REDACTED]", "api_key": "[REDACTED]", "note": "ok"}

    db = SessionLocal()
    try:
        migrations = {
            row.version: row for row in db.scalars(select(SchemaMigration)).all()
        }
        assert {
            "v001_baseline_columns",
            "v002_phase2_risk_and_process_mapping",
            "v007_phase2_audit_treatment_and_mappings",
        }.issubset(set(migrations.keys()))
        assert migrations["v007_phase2_audit_treatment_and_mappings"].checksum is not None

        cats = set(db.scalars(select(RiskCategoryRecord.name)).all())
        assert {
            "Operational",
            "Financial",
            "Compliance",
            "Data Security",
            "Technology",
            "AI and Model",
            "Third-Party",
        }.issubset(cats)
    finally:
        db.close()


def test_phase4_configurable_risk_scoring_engine_and_heatmap_endpoint(client, monkeypatch):
    from fastapi import HTTPException
    import pytest
    from app.services.risk_scoring import (
        RiskScoringConfig,
        SeverityBand,
        calculate_residual_risk,
        calculate_risk_score,
        compute_risk_level,
    )

    # Custom configurable thresholds work without hardcoded constants
    custom_cfg = RiskScoringConfig(
        severity_bands=(
            SeverityBand("Low", 1, 5, "low"),
            SeverityBand("Medium", 6, 12, "medium"),
            SeverityBand("High", 13, 19, "high"),
            SeverityBand("Critical", 20, 25, "critical"),
        )
    )
    assert calculate_risk_score(4, 4) == 16
    assert compute_risk_level(16) == "High"
    assert compute_risk_level(16, config=custom_cfg) == "High"
    assert compute_risk_level(18) == "Critical"
    assert compute_risk_level(18, config=custom_cfg) == "High"

    with pytest.raises(HTTPException) as exc_info:
        calculate_residual_risk(4, 4, "not_evaluated")
    assert exc_info.value.status_code == 400

    res_l, res_i, res_score, res_lvl = calculate_residual_risk(
        4, 4, "effective", explicit_residual_likelihood=2, explicit_residual_impact=2
    )
    assert (res_l, res_i, res_score, res_lvl) == (2, 2, 4, "Low")

    # End-to-end /api/v1/risks/heatmap + status filter + treatment plan persistence
    monkeypatch.setattr(
        "app.services.embedding_service.embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [[0.8, 0.2, 0.0] for _ in texts],
    )
    monkeypatch.setattr(
        "app.services.risk_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Heatmap test findings.",
            "findings": [
                {
                    "risk_title": "Critical Payment SoD Gap",
                    "risk_category": "Financial",
                    "risk_description": "Same person sets up and pays vendors.",
                    "evidence": "Finance Coordinator enters vendor bank details and releases payments.",
                    "likelihood": 5,
                    "impact": 5,
                    "confidence": "high",
                }
            ],
        },
    )

    headers, _ = register_and_get_headers(client, email="heatmap@example.com")
    pdf_bytes = _make_pdf("Finance Coordinator enters vendor bank details and releases payments.")
    up = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers,
        files={"file": ("finance.pdf", pdf_bytes, "application/pdf")},
    )
    doc_id = up.json()["id"]
    analyzed = client.post(f"/api/v1/risks/analyze/{doc_id}", headers=headers, json={})
    risk_id = analyzed.json()["assessments"][0]["id"]

    # Save treatment plan + review
    patched = client.patch(
        f"/api/v1/risks/{risk_id}",
        headers=headers,
        json={
            "control_effectiveness": "ineffective",
            "treatment_plan": "Enforce dual approval and callback verification.",
            "treatment_owner": "Finance Controller",
            "target_date": "2027-01-31",
            "status": "modified",
        },
    )
    assert patched.status_code == 200
    assert patched.json()["treatment_plan"] == "Enforce dual approval and callback verification."

    hm = client.get("/api/v1/risks/heatmap?status=modified", headers=headers)
    assert hm.status_code == 200
    hm_body = hm.json()
    assert hm_body["total_risks"] == 1
    assert hm_body["by_severity"]["Critical"] == 1
    assert hm_body["by_category"]["Financial"] == 1
    assert len(hm_body["matrix"]) == 25
    cell_5_5 = next(c for c in hm_body["matrix"] if c["likelihood"] == 5 and c["impact"] == 5)
    assert cell_5_5["count"] == 1
    assert cell_5_5["severity"] == "Critical"
