import io
import json
from pathlib import Path
from typing import Any
from fastapi import HTTPException, UploadFile, status
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.models import AiModelEvaluation, AuditLog, ModelGovernanceChecklistItem, User
from app.schemas.governance import (
    AiModelEvaluationOut,
    ChecklistItemUpdateRequest,
    ModelGovernanceChecklistItemOut,
)
from app.services.gemini_client import generate_content


SAMPLE_GOVERNANCE_CSV = (
    "age,income,debt_ratio,credit_history_years,gender,y_true,y_pred\n"
    "29,52000,0.28,4,Female,1,1\n"
    "44,88000,0.15,12,Male,1,1\n"
    "23,31000,0.62,1,Female,0,0\n"
    "37,64000,0.34,8,Male,1,1\n"
    "51,95000,0.18,18,Female,1,1\n"
    "26,28000,0.71,2,Male,0,0\n"
    "33,47000,0.45,5,Female,0,1\n"
    "41,72000,0.22,10,Male,1,1\n"
    "28,39000,0.53,3,Female,0,0\n"
    "48,81000,0.24,14,Male,1,1\n"
    "31,43000,0.49,4,Female,0,0\n"
    "39,69000,0.30,9,Male,1,1\n"
    "24,29500,0.66,1,Female,0,0\n"
    "46,91000,0.19,15,Male,1,1\n"
    "35,54000,0.38,6,Female,1,0\n"
    "42,76000,0.26,11,Male,1,1\n"
)

GOVERNANCE_CHECKLIST_TEMPLATE: list[tuple[str, str]] = [
    ("data_quality", "Dataset schema, completeness, and duplicate-row audit completed"),
    ("missing_values", "Missing-value impact assessed across features and labels"),
    ("performance_baseline", "Measured accuracy, precision, recall, and F1 meet threshold"),
    ("confusion_matrix", "False positive / false negative error trade-offs reviewed"),
    ("fairness_bias", "Subgroup fairness evaluated on populated protected-group data"),
    ("explainability", "Model feature importance / explainability verified from data"),
    ("model_inventory", "Model name, version, and intended use documented"),
    ("drift_monitoring", "Production data & prediction drift monitoring plan defined"),
    ("fallback_plan", "Manual fallback / rollback control defined if model degrades"),
    ("human_signoff", "Human risk/governance reviewer sign-off before deployment"),
]

MODEL_EXPLAIN_SYSTEM_PROMPT = """You are an AI Model Risk Governance Specialist.
Explain ONLY the measured machine learning evaluation statistics supplied inside <measured_results> tags in clear business English.
Rules:
1. NEVER alter, recalculate, or fabricate numbers not present in <measured_results>.
2. If fairness or explainability is marked as not evaluated due to missing columns/evidence, state that clearly instead of claiming fairness or explainability was established.
3. Organize your explanation into:
   - What the Measured Metrics Mean in Practice
   - Key Data Quality, Fairness & Explainability Observations
   - Practical Governance Recommendations"""


def _evaluate_fairness(
    df: pd.DataFrame,
    target_col: str,
    pred_col: str,
    protected_col: str | None,
) -> tuple[str, dict[str, Any]]:
    if not protected_col or not protected_col.strip():
        return (
            "not_evaluated_insufficient_evidence",
            {
                "evaluated": False,
                "reason": "No protected-group column was provided; fairness cannot be claimed without subgroup data.",
            },
        )
    col = protected_col.strip()
    if col not in df.columns:
        return (
            "not_evaluated_insufficient_evidence",
            {
                "evaluated": False,
                "reason": f"Protected column '{col}' was not found in the uploaded CSV.",
            },
        )

    clean = df[[col, target_col, pred_col]].dropna()
    clean[col] = clean[col].astype(str).str.strip()
    clean = clean[clean[col] != ""]
    group_counts = clean[col].value_counts()
    valid_groups = [str(g) for g, cnt in group_counts.items() if int(cnt) >= 2]
    if len(valid_groups) < 2:
        return (
            "not_evaluated_insufficient_evidence",
            {
                "evaluated": False,
                "reason": (
                    f"Protected column '{col}' needs at least 2 groups with >=2 samples each "
                    "to compute reliable subgroup fairness metrics."
                ),
            },
        )

    subgroups: list[dict[str, Any]] = []
    acc_values: list[float] = []
    pos_rates: list[float] = []
    unique_labels = sorted(clean[target_col].astype(str).unique().tolist())
    positive_label = unique_labels[-1] if len(unique_labels) == 2 else None

    for grp in valid_groups:
        sub = clean[clean[col] == grp]
        y_t = sub[target_col].astype(str)
        y_p = sub[pred_col].astype(str)
        acc = float(accuracy_score(y_t, y_p))
        acc_values.append(acc)
        entry: dict[str, Any] = {
            "group": grp,
            "sample_count": int(len(sub)),
            "accuracy": round(acc, 4),
        }
        if positive_label is not None:
            pos_rate = float((y_p == positive_label).mean())
            pos_rates.append(pos_rate)
            entry["positive_prediction_rate"] = round(pos_rate, 4)
        subgroups.append(entry)

    acc_gap = round(max(acc_values) - min(acc_values), 4)
    dp_gap = round(max(pos_rates) - min(pos_rates), 4) if len(pos_rates) >= 2 else None
    disparity_flagged = acc_gap > 0.15 or (dp_gap is not None and dp_gap > 0.15)
    return (
        "evaluated",
        {
            "evaluated": True,
            "protected_column": col,
            "subgroups": subgroups,
            "accuracy_disparity_gap": acc_gap,
            "demographic_parity_gap": dp_gap,
            "disparity_flagged": disparity_flagged,
        },
    )


def _evaluate_explainability(
    df: pd.DataFrame,
    target_col: str,
    pred_col: str,
    protected_col: str | None,
) -> tuple[str, dict[str, Any]]:
    excluded = {target_col, pred_col}
    if protected_col and protected_col.strip():
        excluded.add(protected_col.strip())

    candidate_cols = [c for c in df.columns if c not in excluded]
    if not candidate_cols:
        return (
            "not_evaluated_insufficient_features",
            {
                "evaluated": False,
                "reason": "Dataset contains no feature columns beyond target/prediction; feature importance cannot be calculated.",
            },
        )

    numeric_features = [
        c for c in candidate_cols if pd.api.types.is_numeric_dtype(df[c])
    ]
    if not numeric_features:
        return (
            "not_evaluated_insufficient_features",
            {
                "evaluated": False,
                "reason": "No numeric feature columns are available to compute permutation feature importance.",
            },
        )

    clean = df[numeric_features + [pred_col]].dropna()
    if len(clean) < 10:
        return (
            "not_evaluated_insufficient_features",
            {
                "evaluated": False,
                "reason": "At least 10 complete rows with numeric features are required for permutation explainability.",
            },
        )

    y_surrogate = clean[pred_col].astype(str)
    if y_surrogate.nunique() < 2:
        return (
            "not_evaluated_insufficient_features",
            {
                "evaluated": False,
                "reason": "Prediction column contains only one class; surrogate explainability requires >=2 classes.",
            },
        )

    X = clean[numeric_features].astype(float)
    surrogate = RandomForestClassifier(n_estimators=40, random_state=42, max_depth=5)
    surrogate.fit(X, y_surrogate)
    perm = permutation_importance(
        surrogate, X, y_surrogate, n_repeats=5, random_state=42
    )
    importances = [
        {
            "feature": col,
            "importance": round(max(0.0, float(val)), 4),
        }
        for col, val in zip(numeric_features, perm.importances_mean)
    ]
    importances.sort(key=lambda item: item["importance"], reverse=True)
    return (
        "evaluated",
        {
            "evaluated": True,
            "method": "surrogate_permutation_importance",
            "features_evaluated": len(numeric_features),
            "top_features": importances[:10],
        },
    )


def _compute_model_risk_level(
    accuracy: float,
    f1: float,
    missing_pct: float,
    fairness_status: str,
    fairness_report: dict[str, Any],
    explainability_status: str,
) -> str:
    if accuracy < 0.65 or f1 < 0.60 or missing_pct > 20.0:
        return "Critical"
    if fairness_report.get("disparity_flagged"):
        return "High"
    if accuracy < 0.80 or missing_pct > 5.0:
        return "High"
    if fairness_status != "evaluated" or explainability_status != "evaluated":
        return "Medium"
    return "Low"


def evaluate_model_dataset(
    db: Session,
    *,
    upload_file: UploadFile,
    model_name: str,
    model_version: str,
    target_column: str,
    prediction_column: str,
    protected_column: str | None,
    acting_user: User,
) -> AiModelEvaluationOut:
    """Validate uploaded CSV dataset, compute real ML/data-quality metrics, and explain via Gemini."""
    filename = Path(upload_file.filename or "").name
    if not filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only CSV evaluation datasets (.csv) are supported.",
        )

    raw_bytes = upload_file.file.read()
    max_mb = get_settings().effective_max_upload_size_mb
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded CSV dataset is empty.",
        )
    if len(raw_bytes) > max_mb * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Dataset exceeds maximum allowed size of {max_mb} MB.",
        )

    try:
        df = pd.read_csv(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse CSV file: {exc}",
        ) from exc

    if df.empty or len(df.columns) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV dataset must contain at least 2 columns and non-empty rows.",
        )

    target_col = target_column.strip()
    pred_col = prediction_column.strip()
    if target_col not in df.columns or pred_col not in df.columns:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Required columns '{target_col}' and '{pred_col}' must exist in CSV. "
                f"Found columns: {list(df.columns)}"
            ),
        )

    total_cells = int(df.shape[0] * df.shape[1])
    total_missing = int(df.isna().sum().sum())
    missing_pct = round((total_missing / total_cells) * 100.0, 2) if total_cells else 0.0
    missing_by_col = {str(col): int(cnt) for col, cnt in df.isna().sum().items()}
    duplicate_rows = int(df.duplicated().sum())

    eval_df = df[[target_col, pred_col]].dropna()
    if len(eval_df) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least 5 rows with non-missing target and prediction values are required.",
        )

    y_true = eval_df[target_col].astype(str).tolist()
    y_pred = eval_df[pred_col].astype(str).tolist()
    labels = sorted(set(y_true) | set(y_pred))

    acc = round(float(accuracy_score(y_true, y_pred)), 4)
    prec = round(float(precision_score(y_true, y_pred, average="weighted", zero_division=0)), 4)
    rec = round(float(recall_score(y_true, y_pred, average="weighted", zero_division=0)), 4)
    f1 = round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4)
    cm = confusion_matrix(y_true, y_pred, labels=labels).tolist()

    measured_metrics = {
        "accuracy": acc,
        "precision_weighted": prec,
        "recall_weighted": rec,
        "f1_weighted": f1,
        "evaluated_rows": int(len(eval_df)),
        "dropped_incomplete_rows": int(len(df) - len(eval_df)),
    }
    confusion_matrix_data = {"labels": labels, "matrix": cm}
    data_quality_report = {
        "total_rows": int(df.shape[0]),
        "total_columns": int(df.shape[1]),
        "total_missing_cells": total_missing,
        "missing_percentage": missing_pct,
        "missing_by_column": missing_by_col,
        "duplicate_rows": duplicate_rows,
        "target_distribution": {str(k): int(v) for k, v in eval_df[target_col].value_counts().items()},
    }

    fairness_status, fairness_report = _evaluate_fairness(df, target_col, pred_col, protected_column)
    explainability_status, explainability_report = _evaluate_explainability(
        df, target_col, pred_col, protected_column
    )
    model_risk_level = _compute_model_risk_level(
        acc, f1, missing_pct, fairness_status, fairness_report, explainability_status
    )

    measured_summary = {
        "model_name": model_name,
        "model_version": model_version,
        "model_risk_level": model_risk_level,
        "measured_metrics": measured_metrics,
        "data_quality": data_quality_report,
        "fairness": {"status": fairness_status, **fairness_report},
        "explainability": {"status": explainability_status, **explainability_report},
    }

    ai_explanation: str
    if get_settings().gemini_api_key.strip():
        try:
            ai_explanation = generate_content(
                system_prompt=MODEL_EXPLAIN_SYSTEM_PROMPT,
                user_prompt=f"<measured_results>\n{json.dumps(measured_summary, indent=2)}\n</measured_results>",
                temperature=0.2,
            )
        except Exception as exc:
            ai_explanation = (
                f"AI explanation unavailable ({exc}). Measured ML metrics remain accurately computed above."
            )
    else:
        ai_explanation = (
            "GEMINI_API_KEY is not configured; measured ML metrics, confusion matrix, and data quality "
            "results were computed locally in Python."
        )

    evaluation = AiModelEvaluation(
        evaluated_by=acting_user.id,
        model_name=model_name.strip(),
        model_version=model_version.strip() or "1.0",
        dataset_filename=filename,
        target_column=target_col,
        prediction_column=pred_col,
        protected_column=protected_column.strip() if protected_column and protected_column.strip() else None,
        row_count=int(df.shape[0]),
        column_count=int(df.shape[1]),
        measured_metrics=measured_metrics,
        confusion_matrix_data=confusion_matrix_data,
        data_quality_report=data_quality_report,
        fairness_status=fairness_status,
        fairness_report=fairness_report,
        explainability_status=explainability_status,
        explainability_report=explainability_report,
        model_risk_level=model_risk_level,
        ai_business_explanation=ai_explanation,
    )
    db.add(evaluation)
    db.flush()

    initial_status_map = {
        "data_quality": "passed" if duplicate_rows == 0 else "attention_needed",
        "missing_values": "passed" if missing_pct <= 5.0 else "attention_needed",
        "performance_baseline": "passed" if acc >= 0.80 and f1 >= 0.75 else "attention_needed",
        "confusion_matrix": "passed",
        "fairness_bias": (
            "not_evaluated"
            if fairness_status != "evaluated"
            else ("attention_needed" if fairness_report.get("disparity_flagged") else "passed")
        ),
        "explainability": "passed" if explainability_status == "evaluated" else "not_evaluated",
        "model_inventory": "passed",
        "drift_monitoring": "not_evaluated",
        "fallback_plan": "not_evaluated",
        "human_signoff": "not_evaluated",
    }
    for key, label in GOVERNANCE_CHECKLIST_TEMPLATE:
        db.add(
            ModelGovernanceChecklistItem(
                evaluation_id=evaluation.id,
                item_key=key,
                item_label=label,
                status=initial_status_map.get(key, "not_evaluated"),
                updated_by=acting_user.id,
            )
        )

    db.add(
        AuditLog(
            user_id=acting_user.id,
            action="AI_MODEL_EVALUATED",
            resource_type="ai_model_evaluation",
            resource_id=evaluation.id,
            details=(
                f"Evaluated '{evaluation.model_name}' v{evaluation.model_version}: "
                f"Accuracy={acc}, F1={f1}, Risk={model_risk_level}"
            ),
        )
    )
    db.commit()

    refreshed = db.scalar(
        select(AiModelEvaluation)
        .options(joinedload(AiModelEvaluation.checklist_items))
        .where(AiModelEvaluation.id == evaluation.id)
    )
    return AiModelEvaluationOut.model_validate(refreshed)


def list_model_evaluations(
    db: Session,
    owner_user_id: int | None = None,
) -> list[AiModelEvaluationOut]:
    """List AI model evaluations scoped to owner_user_id (or all for admin)."""
    stmt = (
        select(AiModelEvaluation)
        .options(joinedload(AiModelEvaluation.checklist_items))
        .order_by(AiModelEvaluation.id.desc())
    )
    if owner_user_id is not None:
        stmt = stmt.where(AiModelEvaluation.evaluated_by == owner_user_id)
    rows = list(db.scalars(stmt).unique().all())
    return [AiModelEvaluationOut.model_validate(row) for row in rows]


def update_checklist_item(
    db: Session,
    item_id: int,
    payload: ChecklistItemUpdateRequest,
    acting_user: User,
) -> ModelGovernanceChecklistItemOut:
    """Update a model governance checklist item with ownership enforcement."""
    item = db.scalar(
        select(ModelGovernanceChecklistItem)
        .options(joinedload(ModelGovernanceChecklistItem.evaluation))
        .where(ModelGovernanceChecklistItem.id == item_id)
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Checklist item not found.",
        )
    if acting_user.role != "admin" and item.evaluation.evaluated_by != acting_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to update this governance checklist.",
        )

    item.status = payload.status
    if payload.notes is not None:
        item.notes = payload.notes
    item.updated_by = acting_user.id
    db.add(
        AuditLog(
            user_id=acting_user.id,
            action="MODEL_CHECKLIST_UPDATED",
            resource_type="model_governance_checklist",
            resource_id=item.id,
            details=f"Checklist '{item.item_key}' set to {item.status}",
        )
    )
    db.commit()
    db.refresh(item)
    return ModelGovernanceChecklistItemOut.model_validate(item)
