"""Public app info for the mobile client. No login, no personal data."""

from fastapi import APIRouter, Depends, Response

from app import config
from app.ratelimit import public_read_limit

router = APIRouter(prefix="/app", tags=["app"])


@router.get("/min-version", dependencies=[Depends(public_read_limit)])
def min_version(response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "public, max-age=300"
    return {"android": config.MIN_APP_VERSION_ANDROID, "ios": config.MIN_APP_VERSION_IOS}
