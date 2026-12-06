import fitz
from app.services.governance_service import SAMPLE_GOVERNANCE_CSV
from tests.conftest import register_and_get_headers


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(64, 64, 520, 720), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_pdf_report_export_and_audit_logs_isolation(client, monkeypatch):
    assert client.get("/api/v1/reports/export/pdf").status_code == 401
    assert client.get("/api/v1/audit-logs").status_code == 401

    monkeypatch.setattr(
        "app.services.embedding_service.embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [[0.9, 0.1, 0.0] for _ in texts],
    )
    monkeypatch.setattr(
        "app.services.risk_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Report risk summary.",
            "findings": [
                {
                    "risk_title": "Missing MFA Enforcement",
                    "risk_category": "Technology",
                    "risk_description": "Remote access lacks MFA.",
                    "evidence": "Employees connect using password without MFA.",
                    "likelihood": 4,
                    "impact": 5,
                    "confidence": "high",
                }
            ],
        },
    )
    monkeypatch.setattr(
        "app.services.control_service.generate_json",
        lambda system_prompt, user_prompt, temperature=0.1: {
            "summary": "Control review summary.",
            "controls": [
                {
                    "control_name": "Remote Access & MFA Enforcement",
                    "control_description": "Require MFA for cloud login.",
                    "control_category": "Technology",
                    "expected_requirements": ["Named owner", "Quarterly review"],
                    "identified_gaps": ["MFA is not enforced."],
                    "policy_evidence": "Employees connect using password without MFA.",
                    "control_classification": "documented_gap",
                    "recommended_action": "Enable enforced MFA.",
                }
            ],
        },
    )
    monkeypatch.setattr(
        "app.services.governance_service.generate_content",
        lambda system_prompt, user_prompt, temperature=0.2: "Model metrics verified.",
    )

    headers_a, _ = register_and_get_headers(client, email="rep_a@example.com")
    client.cookies.clear()
    headers_b, _ = register_and_get_headers(client, email="rep_b@example.com")
    client.cookies.clear()

    pdf_bytes = _make_pdf("Employees connect using password without MFA.")
    up = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers_a,
        files={"file": ("mfa_policy.pdf", pdf_bytes, "application/pdf")},
    )
    doc_id = up.json()["id"]

    assert client.post(f"/api/v1/risks/analyze/{doc_id}", headers=headers_a, json={}).status_code == 200
    assert client.post(f"/api/v1/controls/analyze/{doc_id}", headers=headers_a, json={}).status_code == 200
    assert (
        client.post(
            "/api/v1/governance/evaluate",
            headers=headers_a,
            files={"file": ("eval.csv", SAMPLE_GOVERNANCE_CSV.encode("utf-8"), "text/csv")},
            data={"model_name": "Credit Model", "protected_column": "gender"},
        ).status_code
        == 201
    )

    # Summary includes risks, controls, model evaluations, and audit logs for User A only
    rep_a = client.get("/api/v1/reports/summary", headers=headers_a)
    assert rep_a.status_code == 200
    body_a = rep_a.json()
    assert body_a["total_assessments"] == 1
    assert len(body_a["control_assessments"]) == 1
    assert len(body_a["model_evaluations"]) == 1

    rep_b = client.get("/api/v1/reports/summary", headers=headers_b).json()
    assert rep_b["total_documents"] == 0
    assert rep_b["control_assessments"] == []
    assert rep_b["model_evaluations"] == []

    # Export PDF and verify valid multi-section PDF via PyMuPDF
    pdf_resp = client.get("/api/v1/reports/export/pdf", headers=headers_a)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.content.startswith(b"%PDF-")

    with fitz.open(stream=pdf_resp.content, filetype="pdf") as parsed_pdf:
        full_text = "\n".join(page.get_text("text") for page in parsed_pdf)
    for expected_heading in (
        "1. Executive Summary",
        "2. Document Analysis Summary",
        "3. Identified Enterprise Risks",
        "5. Internal Control Gap Analysis",
        "6. Supporting Document Evidence",
        "7. Recommended Corrective Actions",
        "8. AI Model Governance Results",
        "9. Reviewer Comments & 10. Approval Status",
        "11. Audit Information",
    ):
        assert expected_heading in full_text

    # Audit logs isolated and filterable
    logs_a = client.get("/api/v1/audit-logs?resource_type=document", headers=headers_a)
    assert logs_a.status_code == 200
    assert len(logs_a.json()) >= 2
    assert all(row["resource_type"] == "document" for row in logs_a.json())

    logs_b = client.get("/api/v1/audit-logs?resource_type=document", headers=headers_b)
    assert logs_b.status_code == 200
    assert logs_b.json() == []
