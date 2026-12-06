from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    BusinessProcess,
    ControlAssessment,
    ControlGap,
    Document,
    RiskAssessment,
    RiskControlMapping,
    User,
)
from app.schemas.process import (
    BusinessProcessCreate,
    BusinessProcessOut,
    BusinessProcessUpdate,
    RiskControlMappingCreate,
    RiskControlMappingOut,
)
from app.services.audit_service import record_audit_event
from app.services.auth_service import ensure_document_access


def list_business_processes(
    db: Session,
    *,
    owner_user_id: int | None = None,
    risk_domain: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[BusinessProcessOut]:
    """List business processes with scoped risk, control, and unresolved-gap aggregate counts."""
    proc_stmt = select(BusinessProcess).order_by(BusinessProcess.process_name.asc())
    if risk_domain:
        proc_stmt = proc_stmt.where(BusinessProcess.risk_domain == risk_domain)
    procs = list(db.scalars(proc_stmt.offset(offset).limit(limit)).all())
    if not procs:
        return []

    proc_ids = [p.id for p in procs]

    risk_q = (
        select(RiskAssessment.process_id, func.count(RiskAssessment.id))
        .join(Document, Document.id == RiskAssessment.document_id)
        .where(RiskAssessment.process_id.in_(proc_ids))
        .group_by(RiskAssessment.process_id)
    )
    if owner_user_id is not None:
        risk_q = risk_q.where(Document.uploaded_by == owner_user_id)
    risk_counts = {pid: cnt for pid, cnt in db.execute(risk_q).all()}

    ctrl_q = (
        select(ControlAssessment.process_id, func.count(ControlAssessment.id))
        .join(Document, Document.id == ControlAssessment.document_id)
        .where(ControlAssessment.process_id.in_(proc_ids))
        .group_by(ControlAssessment.process_id)
    )
    if owner_user_id is not None:
        ctrl_q = ctrl_q.where(Document.uploaded_by == owner_user_id)
    ctrl_counts = {pid: cnt for pid, cnt in db.execute(ctrl_q).all()}

    gap_q = (
        select(RiskAssessment.process_id, func.count(ControlGap.id))
        .join(ControlGap, ControlGap.assessment_id == RiskAssessment.id)
        .join(Document, Document.id == RiskAssessment.document_id)
        .where(
            RiskAssessment.process_id.in_(proc_ids),
            ControlGap.gap_classification != "verified_effective",
            RiskAssessment.status != "approved",
        )
        .group_by(RiskAssessment.process_id)
    )
    if owner_user_id is not None:
        gap_q = gap_q.where(Document.uploaded_by == owner_user_id)
    gap_counts = {pid: cnt for pid, cnt in db.execute(gap_q).all()}

    return [
        BusinessProcessOut(
            id=p.id,
            process_name=p.process_name,
            risk_domain=p.risk_domain,
            description=p.description,
            risk_count=int(risk_counts.get(p.id, 0)),
            control_count=int(ctrl_counts.get(p.id, 0)),
            unresolved_gap_count=int(gap_counts.get(p.id, 0)),
            created_at=p.created_at,
        )
        for p in procs
    ]


def create_business_process(
    db: Session,
    payload: BusinessProcessCreate,
    acting_user: User,
) -> BusinessProcessOut:
    """Create a normalized business process if it does not already exist."""
    existing = db.scalar(
        select(BusinessProcess).where(
            func.lower(BusinessProcess.process_name) == payload.process_name.lower()
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Business process '{existing.process_name}' already exists.",
        )

    proc = BusinessProcess(
        process_name=payload.process_name,
        risk_domain=payload.risk_domain,
        description=payload.description,
    )
    db.add(proc)
    db.flush()

    record_audit_event(
        db,
        user_id=acting_user.id,
        action="PROCESS_CREATED",
        resource_type="business_process",
        resource_id=proc.id,
        details=f"Created business process '{proc.process_name}' ({proc.risk_domain or 'General'})",
        metadata={"process_name": proc.process_name, "risk_domain": proc.risk_domain},
    )
    db.commit()
    db.refresh(proc)
    return BusinessProcessOut(
        id=proc.id,
        process_name=proc.process_name,
        risk_domain=proc.risk_domain,
        description=proc.description,
        created_at=proc.created_at,
    )


def update_business_process(
    db: Session,
    process_id: int,
    payload: BusinessProcessUpdate,
    acting_user: User,
) -> BusinessProcessOut:
    """Update an existing business process."""
    proc = db.get(BusinessProcess, process_id)
    if proc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Business process {process_id} not found.",
        )
    if payload.process_name is not None:
        conflict = db.scalar(
            select(BusinessProcess).where(
                func.lower(BusinessProcess.process_name) == payload.process_name.lower(),
                BusinessProcess.id != process_id,
            )
        )
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Business process '{payload.process_name}' already exists.",
            )
        proc.process_name = payload.process_name
    if payload.risk_domain is not None:
        proc.risk_domain = payload.risk_domain
    if payload.description is not None:
        proc.description = payload.description

    record_audit_event(
        db,
        user_id=acting_user.id,
        action="PROCESS_UPDATED",
        resource_type="business_process",
        resource_id=proc.id,
        details=f"Updated business process '{proc.process_name}'",
        metadata={"process_name": proc.process_name, "risk_domain": proc.risk_domain},
    )
    db.commit()
    db.refresh(proc)
    return list_business_processes(db, owner_user_id=None if acting_user.role == "admin" else acting_user.id, limit=1, offset=0)[0] if False else BusinessProcessOut(
        id=proc.id,
        process_name=proc.process_name,
        risk_domain=proc.risk_domain,
        description=proc.description,
        created_at=proc.created_at,
    )


def delete_business_process(db: Session, process_id: int, acting_user: User) -> dict[str, str]:
    """Delete a business process (Administrator only; linked risks fall back to NULL)."""
    proc = db.get(BusinessProcess, process_id)
    if proc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Business process {process_id} not found.",
        )
    name = proc.process_name
    db.delete(proc)
    record_audit_event(
        db,
        user_id=acting_user.id,
        action="PROCESS_DELETED",
        resource_type="business_process",
        resource_id=process_id,
        details=f"Deleted business process '{name}'",
        metadata={"process_name": name},
    )
    db.commit()
    return {"message": f"Business process '{name}' deleted."}


def assign_risk_to_process(
    db: Session,
    process_id: int,
    risk_id: int,
    acting_user: User,
) -> dict[str, object]:
    """Associate an owned risk assessment with a business process."""
    proc = db.get(BusinessProcess, process_id)
    if proc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Business process {process_id} not found.",
        )
    risk = db.scalar(
        select(RiskAssessment)
        .options(joinedload(RiskAssessment.document))
        .where(RiskAssessment.id == risk_id)
    )
    if risk is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Risk assessment {risk_id} not found.",
        )
    ensure_document_access(risk.document, acting_user)

    risk.process_id = proc.id
    record_audit_event(
        db,
        user_id=acting_user.id,
        action="RISK_PROCESS_MAPPED",
        resource_type="risk_assessment",
        resource_id=risk.id,
        details=f"Mapped risk #{risk.id} to business process '{proc.process_name}'",
        metadata={"process_id": proc.id, "process_name": proc.process_name},
    )
    db.commit()
    return {
        "risk_id": risk.id,
        "process_id": proc.id,
        "process_name": proc.process_name,
    }


def _serialize_mapping(m: RiskControlMapping) -> RiskControlMappingOut:
    return RiskControlMappingOut(
        id=m.id,
        risk_id=m.risk_id,
        risk_title=m.risk.risk_title if m.risk else None,
        risk_category=m.risk.risk_category if m.risk else "",
        process_name=m.risk.process.process_name if m.risk and m.risk.process else None,
        control_assessment_id=m.control_assessment_id,
        control_name=m.control_assessment.control_name if m.control_assessment else "",
        control_category=m.control_assessment.control_category if m.control_assessment else "",
        effectiveness_status=m.control_assessment.effectiveness_status if m.control_assessment else "",
        notes=m.notes,
        created_by=m.created_by,
        created_at=m.created_at,
    )


def list_risk_control_mappings(
    db: Session,
    *,
    owner_user_id: int | None = None,
    risk_id: int | None = None,
    control_assessment_id: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[RiskControlMappingOut]:
    """List risk-to-control mappings scoped to documents accessible by the current user."""
    stmt = (
        select(RiskControlMapping)
        .join(RiskAssessment, RiskAssessment.id == RiskControlMapping.risk_id)
        .join(Document, Document.id == RiskAssessment.document_id)
        .options(
            joinedload(RiskControlMapping.risk).joinedload(RiskAssessment.process),
            joinedload(RiskControlMapping.control_assessment),
        )
        .order_by(RiskControlMapping.id.desc())
    )
    if owner_user_id is not None:
        stmt = stmt.where(Document.uploaded_by == owner_user_id)
    if risk_id is not None:
        stmt = stmt.where(RiskControlMapping.risk_id == risk_id)
    if control_assessment_id is not None:
        stmt = stmt.where(RiskControlMapping.control_assessment_id == control_assessment_id)

    rows = list(db.scalars(stmt.offset(offset).limit(limit)).unique().all())
    return [_serialize_mapping(r) for r in rows]


def create_risk_control_mapping(
    db: Session,
    payload: RiskControlMappingCreate,
    acting_user: User,
) -> RiskControlMappingOut:
    """Associate an owned risk finding with an owned internal control assessment."""
    risk = db.scalar(
        select(RiskAssessment)
        .options(joinedload(RiskAssessment.document), joinedload(RiskAssessment.process))
        .where(RiskAssessment.id == payload.risk_id)
    )
    if risk is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Risk assessment {payload.risk_id} not found.",
        )
    ensure_document_access(risk.document, acting_user)

    ctrl = db.scalar(
        select(ControlAssessment)
        .options(joinedload(ControlAssessment.document))
        .where(ControlAssessment.id == payload.control_assessment_id)
    )
    if ctrl is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Control assessment {payload.control_assessment_id} not found.",
        )
    ensure_document_access(ctrl.document, acting_user)

    dup = db.scalar(
        select(RiskControlMapping).where(
            RiskControlMapping.risk_id == risk.id,
            RiskControlMapping.control_assessment_id == ctrl.id,
        )
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This risk and control assessment are already linked.",
        )

    mapping = RiskControlMapping(
        risk_id=risk.id,
        control_assessment_id=ctrl.id,
        created_by=acting_user.id,
        notes=payload.notes,
    )
    db.add(mapping)
    db.flush()

    record_audit_event(
        db,
        user_id=acting_user.id,
        action="RISK_CONTROL_MAPPED",
        resource_type="risk_control_mapping",
        resource_id=mapping.id,
        details=f"Linked risk #{risk.id} with control '{ctrl.control_name}' (#{ctrl.id})",
        metadata={"risk_id": risk.id, "control_assessment_id": ctrl.id},
    )
    db.commit()

    refreshed = db.scalar(
        select(RiskControlMapping)
        .options(
            joinedload(RiskControlMapping.risk).joinedload(RiskAssessment.process),
            joinedload(RiskControlMapping.control_assessment),
        )
        .where(RiskControlMapping.id == mapping.id)
    )
    return _serialize_mapping(refreshed)


def delete_risk_control_mapping(
    db: Session,
    mapping_id: int,
    acting_user: User,
) -> dict[str, str]:
    """Remove an existing risk-to-control association after ownership check."""
    mapping = db.scalar(
        select(RiskControlMapping)
        .options(joinedload(RiskControlMapping.risk).joinedload(RiskAssessment.document))
        .where(RiskControlMapping.id == mapping_id)
    )
    if mapping is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Risk-control mapping {mapping_id} not found.",
        )
    ensure_document_access(mapping.risk.document, acting_user)
    db.delete(mapping)
    record_audit_event(
        db,
        user_id=acting_user.id,
        action="RISK_CONTROL_UNMAPPED",
        resource_type="risk_control_mapping",
        resource_id=mapping_id,
        details=f"Removed link between risk #{mapping.risk_id} and control #{mapping.control_assessment_id}",
        metadata={"risk_id": mapping.risk_id, "control_assessment_id": mapping.control_assessment_id},
    )
    db.commit()
    return {"message": "Risk-control mapping removed."}
