import hashlib
import hmac
import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import PAYSTACK_SECRET_KEY
from app.dependencies import get_db
from app.payments.confirmation import confirm_payment_by_reference
from app.payments.providers.paystack import PaystackProvider


router = APIRouter()


def verify_paystack_signature(payload: bytes, signature: str | None) -> bool:
    if not PAYSTACK_SECRET_KEY or not signature:
        return False

    expected_signature = hmac.new(
        PAYSTACK_SECRET_KEY.encode(),
        payload,
        hashlib.sha512,
    ).hexdigest()

    return hmac.compare_digest(expected_signature, signature)


@router.post("/payments/webhooks/paystack", status_code=status.HTTP_200_OK)
async def paystack_webhook(
    request: Request,
    db: Session = Depends(get_db),
):
    payload = await request.body()
    signature = request.headers.get("x-paystack-signature")

    if not verify_paystack_signature(payload, signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Paystack signature",
        )

    try:
        event = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook payload",
        ) from exc

    if not isinstance(event, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook payload shape",
        )

    if event.get("event") != "charge.success":
        return {"status": "ignored"}

    data = event.get("data")
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook payload shape",
        )

    provider_reference = data.get("reference")

    if not provider_reference or not isinstance(provider_reference, str):
        return {"status": "ignored"}

    result = confirm_payment_by_reference(
        db=db,
        provider_reference=provider_reference,
        provider=PaystackProvider(),
    )

    if result == "amount_mismatch":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount does not match order payment",
        )

    if result == "reference_mismatch":
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Payment provider reference mismatch",
        )

    if result == "invalid_transition":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid payment status transition",
        )

    if result is None:
        return {"status": "ignored"}

    return {"status": "processed"}
