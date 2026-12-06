from app.services.governance_service import SAMPLE_GOVERNANCE_CSV
from tests.conftest import register_and_get_headers


def test_ai_model_governance_full_metrics_and_strict_evidence_guards(client, monkeypatch):
    assert client.get("/api/v1/governance/evaluations").status_code == 401

    monkeypatch.setattr(
        "app.services.governance_service.generate_content",
        lambda system_prompt, user_prompt, temperature=0.2: (
            "Measured accuracy is real; review subgroup disparities before release."
        ),
    )

    headers_a, _ = register_and_get_headers(client, email="gov_a@example.com")
    client.cookies.clear()
    headers_b, _ = register_and_get_headers(client, email="gov_b@example.com")
    client.cookies.clear()

    # 1) Full dataset with numeric features + populated protected column -> real metrics, fairness & explainability
    res = client.post(
        "/api/v1/governance/evaluate",
        headers=headers_a,
        files={"file": ("credit_eval.csv", SAMPLE_GOVERNANCE_CSV.encode("utf-8"), "text/csv")},
        data={
            "model_name": "Credit Scoring RF",
            "model_version": "2.1",
            "target_column": "y_true",
            "prediction_column": "y_pred",
            "protected_column": "gender",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["measured_metrics"]["evaluated_rows"] == 16
    assert 0.8 <= body["measured_metrics"]["accuracy"] <= 1.0
    assert body["confusion_matrix_data"]["labels"] == ["0", "1"]
    assert body["fairness_status"] == "evaluated"
    assert len(body["fairness_report"]["subgroups"]) == 2
    assert body["explainability_status"] == "evaluated"
    assert len(body["explainability_report"]["top_features"]) == 4
    assert len(body["checklist_items"]) == 10

    # Cross-user cannot modify User A's checklist item
    item_id = body["checklist_items"][0]["id"]
    assert (
        client.patch(
            f"/api/v1/governance/checklist/{item_id}",
            headers=headers_b,
            json={"status": "passed"},
        ).status_code
        == 403
    )

    # 2) Minimal dataset WITHOUT protected group or feature columns -> MUST NOT fabricate fairness or explainability
    minimal_csv = "y_true,y_pred\n1,1\n0,0\n1,1\n0,1\n1,1\n0,0\n"
    min_res = client.post(
        "/api/v1/governance/evaluate",
        headers=headers_a,
        files={"file": ("minimal.csv", minimal_csv.encode("utf-8"), "text/csv")},
        data={
            "model_name": "Minimal Binary Model",
            "model_version": "1.0",
            "target_column": "y_true",
            "prediction_column": "y_pred",
        },
    )
    assert min_res.status_code == 201, min_res.text
    min_body = min_res.json()
    assert min_body["fairness_status"] == "not_evaluated_insufficient_evidence"
    assert min_body["fairness_report"]["evaluated"] is False
    assert min_body["explainability_status"] == "not_evaluated_insufficient_features"
    assert min_body["explainability_report"]["evaluated"] is False

    # 3) Rejects invalid CSV missing required columns
    bad = client.post(
        "/api/v1/governance/evaluate",
        headers=headers_a,
        files={"file": ("bad.csv", b"col1,col2\n1,2\n3,4\n5,6\n", "text/csv")},
        data={
            "model_name": "Bad Model",
            "target_column": "y_true",
            "prediction_column": "y_pred",
        },
    )
    assert bad.status_code == 400
