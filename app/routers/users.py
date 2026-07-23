from app.schemas import UserCreate, UserResponse, UserLogin
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException
from app.dependencies import get_db
from app import crud

router = APIRouter(prefix="/users", tags=["Users"])

@router.post("/register", response_model = UserResponse)
def register_user(user_data: UserCreate, db: Session = Depends(get_db)):
    user = crud.create_user(db=db, user_data=user_data)

    if user is None:
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )
    return user

@router.post("/login", response_model=UserResponse)
def login_user(login_data: UserLogin, db: Session = Depends(get_db)):
    okay_user = crud.authenticate_user(db=db, login_data=login_data)

    if okay_user is None:
        raise HTTPException(status_code=401,
                            detail="Invalid email or password"
                            )
    
    return okay_user
