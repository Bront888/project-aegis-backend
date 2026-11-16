"""Public coverage checks. Names only: no counts, no pharmacy identities."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import config
from app.coverage import any_open_serving, covered_towns, is_covered, is_covered_id
from app.locations import CHAIN_ERROR
from app.dependencies import get_db
from app.ratelimit import public_read_limit

router = APIRouter(prefix="/coverage", tags=["Coverage"], dependencies=[Depends(public_read_limit)])


class Ref(BaseModel):
    id: int
    name: str


class Town(BaseModel):
    id: int | None  # None only for #8 free-text towns while REQUIRE_TOWN_IDS is off
    town: str
    display_name: str
    lga: Ref | None
    state: Ref | None


class CoverageCheck(BaseModel):
    covered: bool
    open_now: bool | None = None  # with town_id: is any pharmacy serving it open now


@router.get("/towns", response_model=list[Town])
def towns(db: Session = Depends(get_db)):
    return covered_towns(db, include_legacy=not config.REQUIRE_TOWN_IDS)


@router.get("/check", response_model=CoverageCheck, response_model_exclude_none=True)
def check(
    town_id: int | None = Query(None, ge=1),
    town: str | None = Query(None),
    db: Session = Depends(get_db),
):
    if town_id is not None:
        covered = is_covered_id(db, town_id)
        return CoverageCheck(covered=covered, open_now=covered and any_open_serving(db, town_id))
    if town is None:
        return CoverageCheck(covered=False)
    if config.REQUIRE_TOWN_IDS:
        raise HTTPException(422, CHAIN_ERROR)  # fixed text, input never echoed
    # #8 free text (no max_length on the parameter: a 422 would echo it back).
    return CoverageCheck(covered=is_covered(db, town))
