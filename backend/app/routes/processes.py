from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User
from app.schemas.process import (
    BusinessProcessCreate,
    BusinessProcessOut,
    BusinessProcessUpdate,
    RiskControlMappingCreate,
    RiskControlMappingOut,
)
from app.services.auth_service import get_current_user, require_roles, scoped_owner_id
from app.services.process_service import (
    assign_risk_to_process,
    create_business_process,
    create_risk_control_mapping,
    delete_business_process,
    delete_risk_control_mapping,
    list_business_processes,
    list_risk_control_mappings,
    update_business_process,
)


router = APIRouter(prefix="/api/v1/processes", tags=["Business Processes & Control Mapping"])


@router.get(
    "",
    response_model=list[BusinessProcessOut],
    summary="List enterprise business processes with scoped risk, control, and gap counts",
)
def get_processes(
    risk_domain: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_limit, ge=1, le=get_settings().max_page_limit),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BusinessProcessOut]:
    return list_business_processes(
        db,
        owner_user_id=scoped_owner_id(current_user),
        risk_domain=risk_domain,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=BusinessProcessOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new business process for risk and control mapping",
)
def post_process(
    payload: BusinessProcessCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessProcessOut:
    return create_business_process(db, payload, current_user)


@router.patch(
    "/{process_id}",
    response_model=BusinessProcessOut,
    summary="Update a business process definition",
)
def patch_process(
    process_id: int,
    payload: BusinessProcessUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessProcessOut:
    return update_business_process(db, process_id, payload, current_user)


@router.delete(
    "/{process_id}",
    summary="Delete a business process (Administrator only)",
)
def remove_process(
    process_id: int,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    return delete_business_process(db, process_id, admin_user)


@router.patch(
    "/{process_id}/risks/{risk_id}",
    summary="Associate an owned risk assessment with a business process",
)
def map_risk_to_process(
    process_id: int,
    risk_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return assign_risk_to_process(db, process_id, risk_id, current_user)


@router.get(
    "/mappings",
    response_model=list[RiskControlMappingOut],
    summary="List risk-to-control associations accessible to the current user",
)
def get_risk_control_mappings(
    risk_id: int | None = Query(default=None),
    control_assessment_id: int | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_limit, ge=1, le=get_settings().max_page_limit),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RiskControlMappingOut]:
    return list_risk_control_mappings(
        db,
        owner_user_id=scoped_owner_id(current_user),
        risk_id=risk_id,
        control_assessment_id=control_assessment_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/mappings",
    response_model=RiskControlMappingOut,
    status_code=status.HTTP_201_CREATED,
    summary="Associate an enterprise risk assessment with an internal control assessment",
)
def post_risk_control_mapping(
    payload: RiskControlMappingCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskControlMappingOut:
    return create_risk_control_mapping(db, payload, current_user)


@router.delete(
    "/mappings/{mapping_id}",
    summary="Remove a risk-to-control association",
)
def remove_risk_control_mapping(
    mapping_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    return delete_risk_control_mapping(db, mapping_id, current_user)
