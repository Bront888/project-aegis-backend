"""Paystack calls for payout accounts: banks, name lookup, subaccounts, recipients.

Security: the secret key stays here; provider error text is never passed to
clients (it can echo account numbers); nothing here logs request bodies.
"""

import logging
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from app import config

BASE_URL = "https://api.paystack.co"

# httpx logs full request URLs at INFO, and the account lookup carries the
# account number in its query string. Keep httpx quiet.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
TIMEOUT = 10.0


class PayoutProviderError(RuntimeError):
    """Paystack could not complete the call. Message is safe to log, never to echo."""


class AccountNotFound(PayoutProviderError):
    """The bank could not resolve that account number."""


@dataclass(frozen=True)
class Bank:
    code: str
    name: str


class PayoutProvider(Protocol):
    def list_banks(self) -> list[Bank]: ...
    def resolve(self, bank_code: str, account_number: str) -> str: ...
    def create_subaccount(self, *, business_name: str, bank_code: str, account_number: str,
                          percentage_charge: float, settlement_schedule: str) -> str: ...
    def update_subaccount(self, code: str, *, business_name: str, bank_code: str, account_number: str,
                          settlement_schedule: str) -> None: ...
    def create_recipient(self, *, name: str, bank_code: str, account_number: str) -> str: ...


def _data(response: httpx.Response, what: str):
    try:
        payload = response.json()
    except ValueError as exc:
        raise PayoutProviderError(f"Paystack {what}: invalid JSON") from exc
    if not isinstance(payload, dict) or not payload.get("status"):
        raise PayoutProviderError(f"Paystack {what}: refused (HTTP {response.status_code})")
    return payload.get("data")


class PaystackPayouts:
    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def _headers(self):
        return {"Authorization": f"Bearer {config.PAYSTACK_SECRET_KEY}", "Content-Type": "application/json"}

    def _call(self, method: str, path: str, what: str, **kw):
        try:
            response = self.client.request(method, f"{BASE_URL}{path}", headers=self._headers(), **kw)
        except httpx.HTTPError as exc:
            raise PayoutProviderError(f"Paystack {what}: network error") from exc
        return response

    def list_banks(self) -> list[Bank]:
        r = self._call("GET", "/bank", "bank list", params={"country": "nigeria", "perPage": 200})
        data = _data(r, "bank list")
        if not isinstance(data, list):
            raise PayoutProviderError("Paystack bank list: invalid data")
        banks = {}
        for b in data:
            if isinstance(b, dict) and b.get("active", True) and isinstance(b.get("code"), str) and isinstance(b.get("name"), str):
                banks.setdefault(b["code"], Bank(code=b["code"], name=b["name"]))
        return sorted(banks.values(), key=lambda b: b.name.casefold())

    def resolve(self, bank_code: str, account_number: str) -> str:
        r = self._call("GET", "/bank/resolve", "account lookup",
                       params={"account_number": account_number, "bank_code": bank_code})
        if r.status_code in (400, 404, 422):
            raise AccountNotFound("account not resolvable")
        data = _data(r, "account lookup")
        name = data.get("account_name") if isinstance(data, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise AccountNotFound("account not resolvable")
        return " ".join(name.split())[:200]

    def create_subaccount(self, *, business_name, bank_code, account_number, percentage_charge,
                          settlement_schedule) -> str:
        r = self._call("POST", "/subaccount", "subaccount create", json={
            "business_name": business_name[:100], "settlement_bank": bank_code,
            "account_number": account_number, "percentage_charge": percentage_charge,
            "settlement_schedule": settlement_schedule})
        data = _data(r, "subaccount create")
        code = data.get("subaccount_code") if isinstance(data, dict) else None
        if not isinstance(code, str) or not code:
            raise PayoutProviderError("Paystack subaccount create: missing code")
        return code

    def update_subaccount(self, code, *, business_name, bank_code, account_number, settlement_schedule) -> None:
        r = self._call("PUT", f"/subaccount/{code}", "subaccount update", json={
            "business_name": business_name[:100], "settlement_bank": bank_code,
            "account_number": account_number, "settlement_schedule": settlement_schedule})
        _data(r, "subaccount update")

    def create_recipient(self, *, name, bank_code, account_number) -> str:
        r = self._call("POST", "/transferrecipient", "recipient create", json={
            "type": "nuban", "name": name[:100], "account_number": account_number,
            "bank_code": bank_code, "currency": "NGN"})
        data = _data(r, "recipient create")
        code = data.get("recipient_code") if isinstance(data, dict) else None
        if not isinstance(code, str) or not code:
            raise PayoutProviderError("Paystack recipient create: missing code")
        return code


_bank_cache: dict = {"at": 0.0, "banks": None}


def cached_banks(provider: PayoutProvider) -> list[Bank]:
    if _bank_cache["banks"] is None or time.monotonic() - _bank_cache["at"] > 86400:
        _bank_cache["banks"] = provider.list_banks()
        _bank_cache["at"] = time.monotonic()
    return _bank_cache["banks"]


def reset_bank_cache() -> None:
    _bank_cache.update(at=0.0, banks=None)


def get_payout_provider() -> PayoutProvider:
    return PaystackPayouts()
