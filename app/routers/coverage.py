"""Public coverage checks. Names only: no counts, no pharmacy identities."""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.coverage import covered_towns, is_covered
from app.dependencies import get_db
from app.ratelimit import public_read_limit

router = APIRouter(prefix="/coverage", tags=["Coverage"], dependencies=[Depends(public_read_limit)])


class Town(BaseModel):
    town: str
    display_name: str


class CoverageCheck(BaseModel):
    covered: bool


@router.get("/towns", response_model=list[Town])
def towns(db: Session = Depends(get_db)):
    return covered_towns(db)


@router.get("/check", response_model=CoverageCheck)
def check(town: str = Query(""), db: Session = Depends(get_db)):
    # No max_length on the parameter: a 422 would echo the input back.
    # Anything over 80 characters simply is not a covered town.
    return CoverageCheck(covered=is_covered(db, town))
