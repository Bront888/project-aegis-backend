from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import crud
from app.dependencies import get_db
from app.models import User
from app.schemas import CareUpdateCreate, CareUpdateResponse
from app.security import require_admin, require_patient

router = APIRouter(prefix="/care", tags=["Care"])


@router.get("/updates", response_model=list[CareUpdateResponse])
def list_care_updates(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient),
):
    return crud.get_care_updates(db=db, current_user=current_user)


@router.post("/updates", response_model=CareUpdateResponse, status_code=201)
def publish_care_update(
    update_data: CareUpdateCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    update = crud.create_care_update(db=db, update_data=update_data)
    if update is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return update
