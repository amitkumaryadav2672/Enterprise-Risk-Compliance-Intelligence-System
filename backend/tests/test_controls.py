import fitz
from sqlalchemy import select

from app.database import SessionLocal
from app.models import SchemaMigration
from app.services.control_service import evaluate_control_five_elements
from tests.conftest import create_privileged_headers, register_and_get_headers


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(64, 64, 520, 720), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_deterministic_five_element_control_evaluation():
    # Exact vague policy example from Phase 3 specification
    checks, missing = evaluate_control_five_elements(
        "Employee access permissions should be reviewed periodically."
    )
    assert checks == {
        "has_owner_reviewer": False,
        "has_review_frequency": False,
        "has_approver": False,
        "has_evidence_maintained": False,
        "has_unauthorized_action": False,
    }
    assert any("periodically" in msg.lower() for msg in missing)
    assert len(missing) == 5

    # Complete explicit policy passes all 5 deterministic checks
    strong_text = (
        "IT Security reviews privileged access quarterly, approved by the Department Manager, "
        "retains audit log evidence for 1 year, and revokes unauthorized access immediately."
    )
    strong_checks, strong_missing = evaluate_control_five_elements(strong_text)
    assert all(strong_checks.values())
    assert strong_missing == []


def test_internal_control_gap_analysis_isolation_and_verification(client, monkeypatch):
    assert client.get("/api/v1/controls").status_code == 401

    monkeypatch.setattr(
        "app.services.embedding_service.embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [[0.9, 0.1, 0.0] for _ in texts],
    )
    monkeypatch.setattr(
        "app.services.control_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Access review control lacks frequency, approver, evidence, and revocation steps.",
            "controls": [
                {
                    "control_name": "Periodic User Access Review & Recertification",
                    "control_description": "Verify user entitlements match current roles.",
                    "control_category": "Data Security",
                    "expected_requirements": [
                        "Named owner",
                        "Quarterly cadence",
                        "Manager sign-off",
                    ],
                    "identified_gaps": ["Review cadence says 'periodically' without a schedule."],
                    "policy_evidence": "Employee access permissions should be reviewed periodically.",
                    "control_classification": "verified_effective",
                    "recommended_action": "Assign IT Security ownership and quarterly audit logs.",
                },
                {
                    "control_name": "AI Model Fairness & Drift Review",
                    "control_description": "Validate ML models prior to release.",
                    "control_category": "AI and Model",
                    "expected_requirements": ["Fairness check", "Drift threshold"],
                    "identified_gaps": ["No AI governance procedure is documented in this policy."],
                    "policy_evidence": "Not mentioned in policy.",
                    "control_classification": "not_mentioned_in_policy",
                    "recommended_action": "Publish an AI Model Governance standard.",
                },
                {
                    "control_name": "Firewall Change Authorization",
                    "control_description": "Verify firewall changes are owned, periodic, approved, logged, and remediated.",
                    "control_category": "Technology Risk",
                    "control_owner": "IT Security",
                    "review_frequency": "quarterly",
                    "expected_requirements": ["Owner", "Frequency", "Approver", "Evidence", "Remediation"],
                    "identified_gaps": [],
                    "policy_evidence": (
                        "IT Security reviews privileged access quarterly, approved by the Department Manager, "
                        "retains audit log evidence, and revokes unauthorized access immediately."
                    ),
                    "control_classification": "incomplete_control_documentation",
                    "ai_confidence": "high",
                    "recommended_action": "Verify Jira tickets during operational audit.",
                },
            ],
        },
    )

    headers_a, _ = register_and_get_headers(client, email="ctrl_a@example.com")
    client.cookies.clear()
    headers_b, _ = register_and_get_headers(client, email="ctrl_b@example.com")
    client.cookies.clear()
    reviewer_headers, _ = create_privileged_headers(
        client, name="Control Reviewer", email="ctrl_rev@example.com", role="reviewer"
    )

    pdf_bytes = _make_pdf(
        "Employee access permissions should be reviewed periodically. "
        "IT Security reviews privileged access quarterly, approved by the Department Manager, "
        "retains audit log evidence, and revokes unauthorized access immediately."
    )
    up = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers_a,
        files={"file": ("access_review.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Cross-user analysis must fail with 403
    assert client.post(f"/api/v1/controls/analyze/{doc_id}", headers=headers_b).status_code == 403

    res = client.post(f"/api/v1/controls/analyze/{doc_id}", headers=headers_a, json={})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["controls_assessed"] == 3

    items = {c["control_category"]: c for c in body["assessments"]}
    ds = items["Data Security"]
    # AI must NOT be allowed to auto-certify verified_effective
    assert ds["control_classification"] == "incomplete_control_documentation"
    assert ds["effectiveness_status"] == "incomplete"
    assert ds["completeness_score"] == 0
    assert ds["supporting_page_number"] == 1
    assert ds["process_name"] == "Information & Data Security"
    assert any("periodically" in g.lower() for g in ds["identified_gaps"])

    ai_ctrl = items["AI and Model"]
    assert ai_ctrl["control_classification"] == "not_mentioned_in_policy"
    assert ai_ctrl["effectiveness_status"] == "undocumented"

    # Policy with all 5 elements documented gets 'documented_sufficiently' (NOT verified_effective!)
    tech_ctrl = items["Technology"]
    assert tech_ctrl["control_classification"] == "documented_sufficiently"
    assert tech_ctrl["effectiveness_status"] == "documented"
    assert tech_ctrl["control_owner"] == "IT Security"
    assert tech_ctrl["review_frequency"] == "quarterly"
    assert tech_ctrl["ai_confidence"] == "high"

    # Cross-user verification blocked
    assert (
        client.patch(
            f"/api/v1/controls/{ds['id']}/verify",
            headers=headers_b,
            json={"effectiveness_status": "verified_effective", "reviewer_notes": "Evidence"},
        ).status_code
        == 403
    )

    # Risk analyst (non-reviewer) cannot mark verified_effective even on own document
    assert (
        client.patch(
            f"/api/v1/controls/{ds['id']}/verify",
            headers=headers_a,
            json={"effectiveness_status": "verified_effective", "reviewer_notes": "Self check"},
        ).status_code
        == 403
    )

    # Reviewer cannot mark verified_effective without operational evidence notes
    assert (
        client.patch(
            f"/api/v1/controls/{ds['id']}/verify",
            headers=reviewer_headers,
            json={"effectiveness_status": "verified_effective", "reviewer_notes": "   "},
        ).status_code
        == 400
    )

    # Independent Reviewer verifies operating effectiveness with evidence notes
    verified = client.patch(
        f"/api/v1/controls/{ds['id']}/verify",
        headers=reviewer_headers,
        json={
            "effectiveness_status": "verified_effective",
            "reviewer_notes": "Confirmed Q1 access review tickets in Jira.",
        },
    )
    assert verified.status_code == 200
    assert verified.json()["effectiveness_status"] == "verified_effective"
    assert verified.json()["control_classification"] == "verified_effective"
    assert verified.json()["review_status"] == "approved"
    assert verified.json()["verified_at"] is not None

    # Migration version recorded
    db = SessionLocal()
    try:
        versions = set(db.scalars(select(SchemaMigration.version)).all())
        assert "v003_phase3_internal_controls" in versions
    finally:
        db.close()
