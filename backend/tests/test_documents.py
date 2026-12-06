import fitz
from tests.conftest import register_and_get_headers


def _build_sample_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_textbox(fitz.Rect(72, 72, 520, 720), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_protected_routes_reject_unauthenticated_requests(client):
    assert client.get("/api/v1/documents").status_code == 401
    assert client.post("/api/v1/rag/ask", json={"question": "Any risks?"}).status_code == 401
    assert client.get("/api/v1/risks").status_code == 401
    assert client.get("/api/v1/reports/summary").status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401


def test_upload_list_get_download_and_delete_document(client):
    headers, _ = register_and_get_headers(client)
    policy_text = (
        "Employee Data Management Policy: "
        "Employee information can be accessed by authorised staff. "
        "Access permissions are managed by the IT department."
    )
    pdf_bytes = _build_sample_pdf_bytes(policy_text)

    upload_resp = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers,
        files={"file": ("employee_data_policy.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_resp.status_code == 201
    uploaded = upload_resp.json()
    doc_id = uploaded["id"]
    assert uploaded["original_filename"] == "employee_data_policy.pdf"
    assert uploaded["page_count"] == 1
    normalized_text = " ".join(uploaded["extracted_text"].split())
    assert "authorised staff" in normalized_text

    list_resp = client.get("/api/v1/documents", headers=headers)
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert items[0]["id"] == doc_id

    get_resp = client.get(f"/api/v1/documents/{doc_id}", headers=headers)
    assert get_resp.status_code == 200
    assert "IT department" in " ".join(get_resp.json()["extracted_text"].split())

    dl_resp = client.get(f"/api/v1/documents/{doc_id}/download", headers=headers)
    assert dl_resp.status_code == 200
    assert dl_resp.content.startswith(b"%PDF-")

    delete_resp = client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
    assert delete_resp.status_code == 200
    assert delete_resp.json()["id"] == doc_id

    missing_resp = client.get(f"/api/v1/documents/{doc_id}", headers=headers)
    assert missing_resp.status_code == 404


def test_scanned_empty_pdf_handled_gracefully(client):
    headers, _ = register_and_get_headers(client, email="scanner@example.com")
    blank_pdf = _build_sample_pdf_bytes("")
    resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("scanned_doc.pdf", blank_pdf, "application/pdf")},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "scanned_or_empty"
    assert body["extracted_text"] == ""
    assert "OCR is not enabled" in (body["analysis_summary"] or "")


def test_rejects_non_pdf_and_fake_pdf_upload(client):
    headers, _ = register_and_get_headers(client, email="validator@example.com")
    response = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("notes.txt", b"plain text", "text/plain")},
    )
    assert response.status_code == 400
    assert "Only PDF files" in response.json()["detail"]

    fake_pdf = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("fake.pdf", b"not a pdf header", "application/pdf")},
    )
    assert fake_pdf.status_code == 400
    assert "Invalid PDF file header" in fake_pdf.json()["detail"]


def test_simplify_pdf_caching_and_isolation(client, monkeypatch):
    calls = {"count": 0}

    def fake_generate(system_prompt: str, user_prompt: str, temperature: float = 0.2) -> str:
        calls["count"] += 1
        return "## What This Document Is About\n- Simple summary [Page 1]."

    monkeypatch.setattr("app.services.simplify_service.generate_content", fake_generate)

    headers_a, _ = register_and_get_headers(client, email="simp_a@example.com")
    client.cookies.clear()
    headers_b, _ = register_and_get_headers(client, email="simp_b@example.com")
    client.cookies.clear()

    pdf_bytes = _build_sample_pdf_bytes("Complex policy text requiring plain-English explanation.")
    up = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers_a,
        files={"file": ("complex.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # First simplify calls Gemini
    r1 = client.post(f"/api/v1/documents/{doc_id}/simplify", headers=headers_a)
    assert r1.status_code == 200
    assert r1.json()["cached"] is False
    assert "Simple summary [Page 1]" in r1.json()["simplified_explanation"]
    assert calls["count"] == 1

    # Second simplify returns cached explanation without calling Gemini again
    r2 = client.post(f"/api/v1/documents/{doc_id}/simplify", headers=headers_a)
    assert r2.status_code == 200
    assert r2.json()["cached"] is True
    assert calls["count"] == 1

    # Cross-user access blocked
    assert client.post(f"/api/v1/documents/{doc_id}/simplify", headers=headers_b).status_code == 403


def test_duplicate_pdf_upload_rejected_and_indexing_failure_reported(client, monkeypatch):
    headers, _ = register_and_get_headers(client, email="dupcheck@example.com")
    pdf_bytes = _build_sample_pdf_bytes("Duplicate check policy text.")

    first = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers,
        files={"file": ("dup.pdf", pdf_bytes, "application/pdf")},
    )
    assert first.status_code == 201

    # Duplicate upload with identical SHA-256 content must return 409 Conflict
    second = client.post(
        "/api/v1/documents/upload?auto_analyze=false",
        headers=headers,
        files={"file": ("dup_copy.pdf", pdf_bytes, "application/pdf")},
    )
    assert second.status_code == 409
    assert "already been uploaded" in second.json()["detail"]

    # When Gemini embedding fails, upload surfaces clear processing_warning instead of faking success
    def fail_embed(*args, **kwargs):
        from fastapi import HTTPException

        raise HTTPException(status_code=502, detail="Simulated Gemini outage")

    monkeypatch.setattr("app.routes.documents.index_document_chunks", fail_embed)
    monkeypatch.setattr("app.config.Settings.gemini_api_key", "fake-test-key", raising=False)
    other_pdf = _build_sample_pdf_bytes("Different PDF content for outage test.")
    from app.config import get_settings

    settings = get_settings()
    old_key = settings.gemini_api_key
    settings.gemini_api_key = "fake-key-for-test"
    try:
        failed_idx = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={"file": ("outage.pdf", other_pdf, "application/pdf")},
        )
    finally:
        settings.gemini_api_key = old_key

    assert failed_idx.status_code == 201
    body = failed_idx.json()
    assert body["status"] == "processed_indexing_failed"
    assert "RAG indexing failed" in (body["processing_warning"] or "")


def test_production_vercel_upload_limit_cap(monkeypatch):
    from app.config import Settings

    s_prod = Settings(ENVIRONMENT="production", SECRET_KEY="prod-secret-key-at-least-32-chars")
    assert s_prod.effective_max_upload_size_mb == 4

    s_dev = Settings(ENVIRONMENT="development")
    assert s_dev.effective_max_upload_size_mb == 10
