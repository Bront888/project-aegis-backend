from app.schemas import UserCreate
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException
from app.dependencies import get_db
from app import crud

router = APIRouter()

@router.post("/register")
def register_user(user: UserCreate, db: Session = Depends(get_db)):
    user = crud.create_user(db=db, user=user)

    if user is None:
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )
    return crud.create_user(db=db, user=user)
