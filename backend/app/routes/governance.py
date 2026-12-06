from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas.governance import (
    AiModelEvaluationOut,
    ChecklistItemUpdateRequest,
    ModelGovernanceChecklistItemOut,
)
from app.services.auth_service import get_current_user
from app.services.governance_service import (
    SAMPLE_GOVERNANCE_CSV,
    evaluate_model_dataset,
    list_model_evaluations,
    update_checklist_item,
)


router = APIRouter(prefix="/api/v1/governance", tags=["AI Model Governance"])


@router.get(
    "/evaluations",
    response_model=list[AiModelEvaluationOut],
    summary="List AI model evaluations owned by the current user",
)
def get_evaluations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AiModelEvaluationOut]:
    owner_filter = None if current_user.role == "admin" else current_user.id
    return list_model_evaluations(db, owner_user_id=owner_filter)


@router.get(
    "/sample-csv",
    response_class=PlainTextResponse,
    summary="Download a sample CSV model evaluation dataset for testing",
)
def download_sample_csv(current_user: User = Depends(get_current_user)) -> PlainTextResponse:
    return PlainTextResponse(
        content=SAMPLE_GOVERNANCE_CSV,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sample_model_eval.csv"'},
    )


@router.post(
    "/evaluate",
    response_model=AiModelEvaluationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Upload an ML evaluation CSV and compute metrics, quality, fairness, and explainability",
)
def evaluate_model(
    file: UploadFile = File(...),
    model_name: str = Form(..., min_length=2, max_length=150),
    model_version: str = Form(default="1.0", max_length=64),
    target_column: str = Form(default="y_true", min_length=1, max_length=100),
    prediction_column: str = Form(default="y_pred", min_length=1, max_length=100),
    protected_column: str | None = Form(default=None, max_length=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AiModelEvaluationOut:
    return evaluate_model_dataset(
        db=db,
        upload_file=file,
        model_name=model_name,
        model_version=model_version,
        target_column=target_column,
        prediction_column=prediction_column,
        protected_column=protected_column,
        acting_user=current_user,
    )


@router.patch(
    "/checklist/{item_id}",
    response_model=ModelGovernanceChecklistItemOut,
    summary="Update a governance checklist item status or reviewer notes",
)
def patch_checklist_item(
    item_id: int,
    payload: ChecklistItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModelGovernanceChecklistItemOut:
    return update_checklist_item(
        db=db,
        item_id=item_id,
        payload=payload,
        acting_user=current_user,
    )
