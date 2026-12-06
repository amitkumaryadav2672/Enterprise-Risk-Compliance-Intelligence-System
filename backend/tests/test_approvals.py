import fitz
from app.database import SessionLocal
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


def test_public_signup_prevents_admin_or_reviewer_self_assignment(client):
    for attempted_role in ("admin", "administrator", "reviewer"):
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "name": "Escalation Attacker",
                "email": f"bad_{attempted_role}@example.com",
                "password": "StrongPass@123",
                "confirm_password": "StrongPass@123",
                "role": attempted_role,
            },
        )
        assert resp.status_code == 422

    # Normal registration defaults strictly to low-privilege risk_analyst
    _, reg = register_and_get_headers(client, email="normal_analyst@example.com")
    assert reg["user"]["role"] == "risk_analyst"


def test_hitl_approval_rbac_workflow_and_decision_audit_trail(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.embedding_service.embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [[0.9, 0.1, 0.0] for _ in texts],
    )
    monkeypatch.setattr(
        "app.services.risk_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Approval workflow finding.",
            "findings": [
                {
                    "risk_title": "Unreviewed Privileged Elevation",
                    "risk_category": "Technology",
                    "risk_description": "Temporary elevated privileges granted via chat without expiry.",
                    "evidence": "Temporary elevated privileges granted upon chat request without expiry.",
                    "likelihood": 4,
                    "impact": 4,
                    "confidence": "high",
                }
            ],
        },
    )

    analyst_headers, analyst_body = register_and_get_headers(
        client, name="Risk Analyst", email="analyst@example.com"
    )
    client.cookies.clear()
    reviewer_headers, reviewer_body = register_and_get_headers(
        client, name="Lead Reviewer", email="reviewer@example.com"
    )
    client.cookies.clear()

    # Non-admin cannot promote users via admin endpoint
    assert (
        client.patch(
            f"/api/v1/auth/users/{reviewer_body['user']['id']}/role",
            headers=analyst_headers,
            json={"role": "reviewer"},
        ).status_code
        == 403
    )

    # Seed an admin in the test dependency DB session to assign reviewer role legitimately
    from app.database import get_db

    db_gen = client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        admin_user = User(
            name="Platform Admin",
            email="admin_gov@example.com",
            password_hash="not-used-directly",
            role="admin",
            is_active=True,
        )
        db.add(admin_user)
        db.commit()
        db.refresh(admin_user)
        admin_token, _ = create_access_token(admin_user)
        admin_headers = {"Authorization": f"Bearer {admin_token}"}
    finally:
        db.close()

    promote = client.patch(
        f"/api/v1/auth/users/{reviewer_body['user']['id']}/role",
        headers=admin_headers,
        json={"role": "reviewer"},
    )
    assert promote.status_code == 200
    assert promote.json()["role"] == "reviewer"

    # Analyst uploads PDF and runs risk analysis
    pdf_bytes = _make_pdf("Temporary elevated privileges granted upon chat request without expiry.")
    up = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=analyst_headers,
        files={"file": ("priv.pdf", pdf_bytes, "application/pdf")},
    )
    doc_id = up.json()["id"]
    analyzed = client.post(f"/api/v1/risks/analyze/{doc_id}", headers=analyst_headers, json={})
    finding_id = analyzed.json()["assessments"][0]["id"]

    # Analyst CANNOT finalize approval decision via /decision (403)
    blocked = client.post(
        f"/api/v1/risks/{finding_id}/decision",
        headers=analyst_headers,
        json={"decision": "approved", "review_comments": "Self-approving"},
    )
    assert blocked.status_code == 403

    # Reviewer requests changes first, then approves
    req_changes = client.post(
        f"/api/v1/risks/{finding_id}/decision",
        headers=reviewer_headers,
        json={"decision": "changes_requested", "review_comments": "Add target remediation date."},
    )
    assert req_changes.status_code == 200
    assert req_changes.json()["status"] == "changes_requested"

    approved = client.post(
        f"/api/v1/risks/{finding_id}/decision",
        headers=reviewer_headers,
        json={"decision": "approved", "review_comments": "Verified evidence and treatment plan."},
    )
    assert approved.status_code == 200
    app_body = approved.json()
    assert app_body["status"] == "approved"
    assert len(app_body["approvals"]) == 2
    assert app_body["approvals"][0]["new_status"] == "approved"
    assert app_body["approvals"][0]["previous_status"] == "changes_requested"
    assert app_body["approvals"][0]["reviewer_id"] == reviewer_body["user"]["id"]
