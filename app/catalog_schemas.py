from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

MAX_PRICE_KOBO = 100_000_000  # 1,000,000 naira per unit
MAX_STOCK = 100_000
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
Desc = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


def reject_unsafe_text(value: str | None) -> str | None:
    """Block spreadsheet-formula injection and control characters in text."""
    if value is None:
        return value
    if value.startswith(_FORMULA_PREFIXES):
        raise ValueError("text must not start with = + - @")
    if any(ord(ch) < 32 and ch not in "\n" for ch in value):
        raise ValueError("text contains control characters")
    return value


class MedicineBase(BaseModel):
    name: Name
    generic_name: Name | None = None
    category: Short = "General"
    strength: Short = ""
    dosage_form: Short = ""
    description: Desc | None = None
    pack: Short | None = None  # e.g. "Pack of 10 tablets"

    @field_validator("name", "generic_name", "category", "strength", "dosage_form", "description", "pack")
    @classmethod
    def _safe(cls, value):
        return reject_unsafe_text(value)


class MedicineCreate(MedicineBase):
    # Fail-safe default: prescription required.
    requires_prescription: bool = True


class MedicineUpdate(BaseModel):
    name: Name | None = None
    generic_name: Name | None = None
    category: Short | None = None
    strength: Short | None = None
    dosage_form: Short | None = None
    description: Desc | None = None
    pack: Short | None = None
    requires_prescription: bool | None = None
    is_active: bool | None = None

    @field_validator("name", "generic_name", "category", "strength", "dosage_form", "description", "pack")
    @classmethod
    def _safe(cls, value):
        return reject_unsafe_text(value)


class MedicineAdminResponse(BaseModel):
    id: int
    name: str
    generic_name: str | None
    category: str
    strength: str
    dosage_form: str
    description: str | None
    pack: str | None = None
    requires_prescription: bool
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MedicineListItem(BaseModel):
    id: int
    name: str
    generic_name: str | None
    category: str
    strength: str
    dosage_form: str
    description: str | None
    requires_prescription: bool
    from_price_kobo: int
    pharmacies_available: int


class MedicineListResponse(BaseModel):
    items: list[MedicineListItem]
    total: int


class Offer(BaseModel):
    pharmacy_id: int
    pharmacy_name: str
    city: str
    price_kobo: int
    stock_quantity: int
    is_open: bool = True


class OfferRow(BaseModel):
    medicine_id: int
    name: str
    generic_name: str | None
    strength: str
    dosage_form: str
    pack: str | None
    requires_prescription: bool
    category: str
    pharmacy_id: int
    pharmacy_name: str
    town: str
    town_id: int | None
    price_kobo: int
    stock_level: str  # "in" | "low"
    is_open: bool


class OfferListResponse(BaseModel):
    items: list[OfferRow]
    total: int


class MedicineDetail(BaseModel):
    id: int
    name: str
    generic_name: str | None
    category: str
    strength: str
    dosage_form: str
    description: str | None
    requires_prescription: bool
    offers: list[Offer]


class PharmacyCatalogItem(BaseModel):
    medicine_id: int
    name: str
    generic_name: str | None
    category: str
    strength: str
    dosage_form: str
    requires_prescription: bool
    price_kobo: int
    stock_quantity: int


class PharmacyCatalogResponse(BaseModel):
    pharmacy_id: int
    pharmacy_name: str
    items: list[PharmacyCatalogItem]
    total: int


class InventoryUpdate(BaseModel):
    price_kobo: int = Field(gt=0, le=MAX_PRICE_KOBO)
    stock_quantity: int = Field(ge=0, le=MAX_STOCK)
    is_available: bool = True


class InventoryItem(BaseModel):
    medicine_id: int
    name: str
    strength: str
    dosage_form: str
    requires_prescription: bool
    price_kobo: int
    stock_quantity: int
    is_available: bool


class ImportRowError(BaseModel):
    row: int
    message: str


class ImportResult(BaseModel):
    dry_run: bool
    committed: bool
    total_rows: int
    valid_rows: int
    created: int
    errors: list[ImportRowError]
