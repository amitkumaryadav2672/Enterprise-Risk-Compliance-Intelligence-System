import math
import re
from sqlalchemy.orm import Session
from app.database import get_db
from app.services.embedding_service import retrieve_similar_chunks
from app.services.rag_service import PDF_ONLY_NOT_FOUND_MESSAGE
from tests.conftest import register_and_get_headers


DOMAIN_VOCAB = [
    ["employee", "hr", "staff", "payroll", "retention", "disposal", "onboarding"],
    ["financial", "invoice", "payment", "vendor", "bank", "segregation", "reconciliation"],
    ["third-party", "vendor", "procurement", "soc", "iso", "dpa", "sftp", "sub-processor"],
    ["security", "laptop", "mfa", "encryption", "incident", "phishing", "backup", "restoration"],
    ["access", "credential", "privileged", "admin", "remote", "vpn", "elevated"],
]


def _deterministic_domain_embed(text: str) -> list[float]:
    tokens = set(re.findall(r"[a-z0-9-]+", text.lower()))
    vec = [float(sum(1 for kw in group if kw in tokens)) for group in DOMAIN_VOCAB]
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return [0.0] * len(DOMAIN_VOCAB)
    return [v / norm for v in vec]


def test_rag_evaluation_across_five_sample_policies(client, monkeypatch):
    """Evaluate retrieval Precision@K, Recall@K, strict PDF-only isolation, and citations."""
    monkeypatch.setattr(
        "app.services.embedding_service.embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [_deterministic_domain_embed(t) for t in texts],
    )
    monkeypatch.setattr(
        "app.services.embedding_service.embed_text",
        lambda query, task_type="RETRIEVAL_QUERY": _deterministic_domain_embed(query),
    )

    def fake_rag_answer(system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        match = re.search(r'source="([^"]+)"\s+page="([^"]+)"', user_prompt)
        if not match:
            return PDF_ONLY_NOT_FOUND_MESSAGE
        doc_name, page_label = match.group(1), match.group(2)
        return f"Grounded finding from policy evidence [{doc_name}, {page_label}]."

    monkeypatch.setattr("app.services.rag_service.generate_content", fake_rag_answer)

    headers, body = register_and_get_headers(client, email="eval@example.com")
    user_id = body["user"]["id"]

    seed = client.post("/api/v1/documents/seed-samples", headers=headers)
    assert seed.status_code == 200
    seeded_docs = {d["original_filename"]: d["id"] for d in seed.json()["documents"]}
    assert len(seeded_docs) == 5

    eval_cases = [
        (
            "What are the payroll and employee HR record retention gaps?",
            "Employee_Data_Management_Policy.pdf",
        ),
        (
            "Explain invoice payment approval thresholds and bank segregation of duties.",
            "Financial_Transaction_Approval_Policy.pdf",
        ),
        (
            "Does vendor onboarding require SOC 2, DPA, or sub-processor controls?",
            "Vendor_Management_Policy.pdf",
        ),
        (
            "What incident phishing SLA, MFA encryption, and backup restoration issues exist?",
            "Information_Security_Policy.pdf",
        ),
        (
            "How are shared privileged admin credentials and VPN remote access controlled?",
            "Access_Control_Policy.pdf",
        ),
    ]

    # 1) Benchmark multi-document chunk retrieval Precision@1 & Recall@2
    db_gen = client.app.dependency_overrides[get_db]()
    db: Session = next(db_gen)
    try:
        hits_at_1 = 0
        recall_hits_at_2 = 0
        for question, expected_doc in eval_cases:
            chunks = retrieve_similar_chunks(db, query=question, owner_user_id=user_id, top_k=2)
            names = [c.document_name for c in chunks]
            if names and names[0] == expected_doc:
                hits_at_1 += 1
            if expected_doc in names:
                recall_hits_at_2 += 1
        assert hits_at_1 / len(eval_cases) >= 0.8
        assert recall_hits_at_2 / len(eval_cases) == 1.0
    finally:
        db.close()

    # 2) Verify /api/v1/rag/ask answers strictly from the selected PDF with citations
    citation_correct = 0
    for question, expected_doc in eval_cases:
        resp = client.post(
            "/api/v1/rag/ask",
            headers=headers,
            json={"question": question, "document_id": seeded_docs[expected_doc], "top_k": 2},
        )
        assert resp.status_code == 200
        ans_body = resp.json()
        assert all(s["document_name"] == expected_doc for s in ans_body["sources"])
        if f"[{expected_doc}, Page 1]" in ans_body["answer"]:
            citation_correct += 1
    assert citation_correct == 5

    # 3) Verify cross-PDF question & unrelated general-knowledge question trigger PDF-only fallback
    unrelated = client.post(
        "/api/v1/rag/ask",
        headers=headers,
        json={
            "question": "Who is the current Prime Minister of India?",
            "document_id": seeded_docs["Employee_Data_Management_Policy.pdf"],
            "top_k": 3,
        },
    )
    assert unrelated.status_code == 200
    assert unrelated.json()["answer"] == PDF_ONLY_NOT_FOUND_MESSAGE
    assert unrelated.json()["sources"] == []
