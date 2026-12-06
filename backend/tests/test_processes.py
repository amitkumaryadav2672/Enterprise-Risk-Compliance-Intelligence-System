import fitz
from tests.conftest import create_privileged_headers, register_and_get_headers


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(64, 64, 520, 720), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_business_process_crud_risk_control_mapping_and_filters(client, monkeypatch):
    assert client.get("/api/v1/processes").status_code == 401

    monkeypatch.setattr(
        "app.services.embedding_service.embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [[0.8, 0.2, 0.0] for _ in texts],
    )
    monkeypatch.setattr(
        "app.services.risk_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Onboarding access gap identified.",
            "findings": [
                {
                    "risk_title": "Unauthorized Onboarding Access",
                    "risk_category": "Data Security",
                    "risk_description": "New hires granted default system roles without manager sign-off.",
                    "evidence": "New employees receive default ERP access on day one.",
                    "likelihood": 4,
                    "impact": 4,
                    "confidence": "high",
                }
            ],
        },
    )
    monkeypatch.setattr(
        "app.services.control_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Onboarding access control review.",
            "controls": [
                {
                    "control_name": "Access Approval Before Provisioning",
                    "control_description": "Require manager sign-off prior to granting ERP access.",
                    "control_category": "Data Security",
                    "policy_evidence": "New employees receive default ERP access on day one.",
                    "control_classification": "documented_gap",
                    "recommended_action": "Enforce manager approval before account provisioning.",
                }
            ],
        },
    )

    headers_a, _ = register_and_get_headers(client, email="proc_a@example.com")
    client.cookies.clear()
    headers_b, _ = register_and_get_headers(client, email="proc_b@example.com")
    client.cookies.clear()
    admin_headers, _ = create_privileged_headers(
        client, name="Admin Proc", email="proc_admin@example.com", role="admin"
    )

    # Create a business process and enforce duplicate check
    proc_res = client.post(
        "/api/v1/processes",
        headers=headers_a,
        json={
            "process_name": "Employee Onboarding",
            "risk_domain": "Data Security Risk",
            "description": "Joiner/mover/leaver account provisioning workflow.",
        },
    )
    assert proc_res.status_code == 201, proc_res.text
    proc = proc_res.json()
    assert proc["risk_domain"] == "Data Security"

    assert (
        client.post(
            "/api/v1/processes",
            headers=headers_a,
            json={"process_name": "Employee Onboarding", "risk_domain": "Data Security"},
        ).status_code
        == 409
    )

    # Upload & analyze risk + control
    up = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers_a,
        files={
            "file": (
                "onboarding.pdf",
                _make_pdf("New employees receive default ERP access on day one."),
                "application/pdf",
            )
        },
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    risk_id = client.post(f"/api/v1/risks/analyze/{doc_id}", headers=headers_a, json={}).json()["assessments"][0]["id"]
    ctrl_id = client.post(f"/api/v1/controls/analyze/{doc_id}", headers=headers_a, json={}).json()["assessments"][0]["id"]

    # Map risk to Employee Onboarding process (cross-user rejected with 403)
    assert client.patch(f"/api/v1/processes/{proc['id']}/risks/{risk_id}", headers=headers_b).status_code == 403
    assert client.patch(f"/api/v1/processes/{proc['id']}/risks/{risk_id}", headers=headers_a).status_code == 200

    # Link risk <-> control assessment (cross-user rejected with 403, duplicates 409)
    assert (
        client.post(
            "/api/v1/processes/mappings",
            headers=headers_b,
            json={"risk_id": risk_id, "control_assessment_id": ctrl_id},
        ).status_code
        == 403
    )
    map_res = client.post(
        "/api/v1/processes/mappings",
        headers=headers_a,
        json={"risk_id": risk_id, "control_assessment_id": ctrl_id, "notes": "Primary preventive control"},
    )
    assert map_res.status_code == 201
    mapping_id = map_res.json()["id"]

    assert (
        client.post(
            "/api/v1/processes/mappings",
            headers=headers_a,
            json={"risk_id": risk_id, "control_assessment_id": ctrl_id},
        ).status_code
        == 409
    )

    # Verify process aggregation counts, risk/heatmap process_id + treatment_status filters, and metadata
    procs_a = client.get("/api/v1/processes", headers=headers_a).json()
    onboarding_a = next(p for p in procs_a if p["id"] == proc["id"])
    assert onboarding_a["risk_count"] == 1
    assert onboarding_a["unresolved_gap_count"] >= 1

    # User B sees 0 risks under Employee Onboarding
    procs_b = client.get("/api/v1/processes", headers=headers_b).json()
    onboarding_b = next(p for p in procs_b if p["id"] == proc["id"])
    assert onboarding_b["risk_count"] == 0

    filtered = client.get(
        f"/api/v1/risks?process_id={proc['id']}&treatment_status=not_started",
        headers=headers_a,
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert ctrl_id in filtered.json()[0]["linked_control_ids"]

    heatmap = client.get(f"/api/v1/risks/heatmap?process_id={proc['id']}", headers=headers_a)
    assert heatmap.status_code == 200
    assert heatmap.json()["total_risks"] == 1

    meta = client.get("/api/v1/risks/metadata", headers=headers_a)
    assert meta.status_code == 200
    assert len(meta.json()["categories"]) == 7
    assert "documented_effectiveness_reduction" in meta.json()["residual_calculation_documentation"]

    # Delete mapping & verify admin-only process deletion
    assert client.delete(f"/api/v1/processes/mappings/{mapping_id}", headers=headers_a).status_code == 200
    assert client.delete(f"/api/v1/processes/{proc['id']}", headers=headers_a).status_code == 403
    assert client.delete(f"/api/v1/processes/{proc['id']}", headers=admin_headers).status_code == 200
