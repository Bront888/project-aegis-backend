from sqlalchemy import (
    Boolean,
    Float,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Index,
    Text,
    Time,
    UniqueConstraint,
    event,
    text as sa_text,
)
from sqlalchemy.orm import DeclarativeBase, mapped_column
from datetime import date, datetime, timezone


class Base(DeclarativeBase):
    pass


class Order(Base):
    __tablename__ = "orders"

    id = mapped_column(Integer, primary_key=True)
    patient_id = mapped_column(ForeignKey("users.id"), nullable=False)
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=False)
    courier_id = mapped_column(ForeignKey("users.id"), nullable=True)
    medicine_name = mapped_column(String, nullable=False)
    quantity = mapped_column(Integer, nullable=False)
    prescription_required = mapped_column(Boolean, nullable=False, default=False)
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = mapped_column(
        DateTime,
        nullable=True,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    internal_notes = mapped_column(String, nullable=True)
    status = mapped_column(String, nullable=False, default="pending")

    # Catalog (checkout) orders only. All amounts are integer kobo and are
    # frozen at checkout: later config changes never alter them. NULL
    # total_kobo marks a legacy free-text order (no server price).
    delivery_address = mapped_column(String, nullable=True)
    # Frozen at checkout from the pharmacy's service area (contract update #8).
    delivery_town = mapped_column(String(80), nullable=True)
    delivery_town_id = mapped_column(ForeignKey("towns.id"), nullable=True)
    subtotal_kobo = mapped_column(Integer, nullable=True)
    service_fee_kobo = mapped_column(Integer, nullable=True)
    delivery_fee_kobo = mapped_column(Integer, nullable=True)
    total_kobo = mapped_column(Integer, nullable=True)
    commission_bps = mapped_column(Integer, nullable=True)
    commission_kobo = mapped_column(Integer, nullable=True)
    pharmacy_payout_kobo = mapped_column(Integer, nullable=True)
    courier_payout_kobo = mapped_column(Integer, nullable=True)
    # True while this order's items are still reserved out of stock.
    # Delivery code (#3 section 6): never stored. The code is derived from a
    # random salt and the server secret, so the database alone cannot reveal it.
    delivery_code_salt = mapped_column(String(32), nullable=True)
    delivery_code_attempts = mapped_column(Integer, nullable=False, default=0, server_default="0")
    delivery_code_locked = mapped_column(Boolean, nullable=False, default=False, server_default=sa_text("false"))
    delivery_failed_reason = mapped_column(String(20), nullable=True)
    delivery_failed_note = mapped_column(String(300), nullable=True)
    delivery_failed_at = mapped_column(DateTime, nullable=True)
    stock_reserved = mapped_column(Boolean, nullable=False, default=False)


class OrderItem(Base):
    """One purchased line. Name and unit price are copied at purchase time."""

    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "medicine_id", name="uq_order_item_medicine"),
        CheckConstraint("quantity > 0", name="ck_order_item_quantity_positive"),
        CheckConstraint("unit_price_kobo > 0", name="ck_order_item_price_positive"),
    )

    id = mapped_column(Integer, primary_key=True)
    order_id = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    medicine_id = mapped_column(ForeignKey("medicines.id"), nullable=False)
    medicine_name = mapped_column(String, nullable=False)
    requires_prescription = mapped_column(Boolean, nullable=False, default=True)
    unit_price_kobo = mapped_column(Integer, nullable=False)
    quantity = mapped_column(Integer, nullable=False)


class Pharmacy(Base):
    __tablename__ = "pharmacies"

    id = mapped_column(Integer, primary_key=True)
    name = mapped_column(String, nullable=False)
    city = mapped_column(String, nullable=False)
    # NULL means "use COMMISSION_DEFAULT_BPS".
    commission_rate_bps = mapped_column(Integer, nullable=True)
    # Optional time-limited launch rate: used for orders checked out on or
    # before launch_commission_until (Lagos date). Frozen on each order.
    launch_commission_bps = mapped_column(Integer, nullable=True)
    launch_commission_until = mapped_column(Date, nullable=True)
    # Open/closed toggle (16 Nov). Effective state: open_flag and not past
    # open_until. open_until is set from auto_close_time (Lagos) when opened.
    open_flag = mapped_column(Boolean, nullable=False, default=True, server_default=sa_text("true"))
    open_until = mapped_column(DateTime, nullable=True)
    auto_close_time = mapped_column(Time, nullable=True)
    open_changed_at = mapped_column(DateTime, nullable=True)

    @property
    def is_open(self) -> bool:
        from app.opening import is_open
        return is_open(self)
    # Location picked from the list (contract update #10). `city` stays for old
    # screens and is set from the town's name once a town is chosen.
    state_id = mapped_column(ForeignKey("states.id"), nullable=True)
    lga_id = mapped_column(ForeignKey("lgas.id"), nullable=True)
    town_id = mapped_column(ForeignKey("towns.id"), nullable=True)
    street_address = mapped_column(String(300), nullable=True)


class PharmacyServiceArea(Base):
    """A town a pharmacy delivers to. Set by admins only (contract update #8)."""

    __tablename__ = "pharmacy_service_areas"
    __table_args__ = (UniqueConstraint("pharmacy_id", "town", name="uq_service_area_pharmacy_town"),)

    id = mapped_column(Integer, primary_key=True)
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=False, index=True)
    town = mapped_column(String(80), nullable=False, index=True)  # normalised
    town_id = mapped_column(ForeignKey("towns.id"), nullable=True, index=True)  # #10; NULL = legacy text row
    display_name = mapped_column(String(80), nullable=False)


class User(Base):
    __tablename__ = "users"

    id = mapped_column(Integer, primary_key=True)
    full_name = mapped_column(String, nullable=False)
    email = mapped_column(String, nullable=False, unique=True)
    phone_number = mapped_column(String, nullable=False, unique=True)
    date_of_birth = mapped_column(Date, nullable=True)
    residential_address = mapped_column(String, nullable=True)
    profile_picture = mapped_column(String, nullable=True)
    hashed_password = mapped_column(String, nullable=False)
    role = mapped_column(String, nullable=False) # e.g., 'patient', 'pharmacist', 'courier', 'admin'
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=True)
    # Home town (patients) or riding town (couriers) or stated pharmacy town
    # (pharmacist applicants). Personal data: only the user and admins see it.
    state_id = mapped_column(ForeignKey("states.id"), nullable=True)
    lga_id = mapped_column(ForeignKey("lgas.id"), nullable=True)
    town_id = mapped_column(ForeignKey("towns.id"), nullable=True)
    # created_at = mapped_column(datetime, nullable=False, default=datetime.utcnow)


class PharmacistProfile(Base):
    __tablename__ = "pharmacist_profiles"

    id = mapped_column(Integer, primary_key=True)
    user_id = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    pcn_number = mapped_column(String, nullable=False, unique=True)
    license_number = mapped_column(String, nullable=False, unique=True)
    license_expiry_date = mapped_column(Date, nullable=False)
    professional_document = mapped_column(String, nullable=False)
    government_id_type = mapped_column(String, nullable=False)
    government_id_number = mapped_column(String, nullable=False)
    government_id_document = mapped_column(String, nullable=False)
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=False)
    professional_position = mapped_column(String, nullable=False)
    emergency_contact_name = mapped_column(String, nullable=False)
    emergency_contact_relationship = mapped_column(String, nullable=False)
    emergency_contact_phone = mapped_column(String, nullable=False)
    verification_status = mapped_column(String, nullable=False, server_default='pending')


class CourierProfile(Base):
    __tablename__ = "courier_profiles"

    id = mapped_column(Integer, primary_key=True)
    user_id = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    government_id_type = mapped_column(String, nullable=False)
    government_id_number = mapped_column(String, nullable=False)
    government_id_document = mapped_column(String, nullable=False)
    profile_document = mapped_column(String, nullable=False)
    vehicle_type = mapped_column(String, nullable=False)
    vehicle_registration_number = mapped_column(String, nullable=False)
    driver_license_number = mapped_column(String, nullable=False, unique=True)
    driver_license_expiry_date = mapped_column(Date, nullable=False)
    driver_license_document = mapped_column(String, nullable=False)
    delivery_coverage_area = mapped_column(String, nullable=False)
    emergency_contact_name = mapped_column(String, nullable=False)
    emergency_contact_relationship = mapped_column(String, nullable=False)
    emergency_contact_phone = mapped_column(String, nullable=False)
    verification_status = mapped_column(
        String,
        nullable=False,
        server_default="pending"
    )


class ProfessionalVerificationAudit(Base):
    __tablename__ = "professional_verification_audits"

    id = mapped_column(Integer, primary_key=True, index=True)
    professional_user_id = mapped_column(ForeignKey("users.id"), nullable=False)
    professional_role = mapped_column(String, nullable=False)
    previous_status = mapped_column(String, nullable=False)
    new_status = mapped_column(String, nullable=False)
    performed_by = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    rejection_reason = mapped_column(String, nullable=True)


class Prescription(Base):
    __tablename__ = "prescriptions"

    id = mapped_column(Integer, primary_key=True)
    patient_id = mapped_column(ForeignKey("users.id"), nullable=False)
    order_id = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    document_reference = mapped_column(String, nullable=False)
    status = mapped_column(
        String,
        nullable=False,
        server_default="pending_review",
    )
    submitted_at = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    reviewed_at = mapped_column(DateTime, nullable=True)
    reviewed_by = mapped_column(ForeignKey("users.id"), nullable=True)
    review_notes = mapped_column(String, nullable=True)


class PrescriptionAudit(Base):
    __tablename__ = "prescription_audits"

    id = mapped_column(Integer, primary_key=True, index=True)
    prescription_id = mapped_column(
        ForeignKey("prescriptions.id"),
        nullable=False,
    )
    action = mapped_column(String, nullable=False)
    status = mapped_column(String, nullable=False)
    performed_by = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
    )
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    notes = mapped_column(String, nullable=True)


class CareUpdate(Base):
    __tablename__ = "care_updates"

    id = mapped_column(Integer, primary_key=True, index=True)
    patient_id = mapped_column(ForeignKey("users.id"), nullable=False)
    title = mapped_column(String, nullable=False)
    message = mapped_column(String, nullable=False)
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class Payment(Base):
    __tablename__ = "payments"

    id = mapped_column(Integer, primary_key=True, index=True)
    order_id = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    patient_id = mapped_column(ForeignKey("users.id"), nullable=False)
    amount_kobo = mapped_column(Integer, nullable=False)
    currency = mapped_column(String, nullable=False, default="NGN")
    status = mapped_column(String, nullable=False, default="pending")
    provider = mapped_column(String, nullable=True)
    provider_reference = mapped_column(String, nullable=True, unique=True)
    idempotency_key = mapped_column(String, nullable=True, unique=True)
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class CourierEarningPolicy(Base):
    __tablename__ = "courier_earning_policies"

    id = mapped_column(Integer, primary_key=True)
    amount_kobo = mapped_column(Integer, nullable=False)
    currency = mapped_column(String, nullable=False, default="NGN")
    active = mapped_column(Boolean, nullable=False, default=True)
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class CourierEarning(Base):
    __tablename__ = "courier_earnings"

    id = mapped_column(Integer, primary_key=True)
    courier_id = mapped_column(ForeignKey("users.id"), nullable=False)
    order_id = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    amount_kobo = mapped_column(Integer, nullable=False)
    currency = mapped_column(String, nullable=False, default="NGN")
    status = mapped_column(String, nullable=False, default="available")
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class CourierLedgerEntry(Base):
    """Append-only. Corrections are new entries."""

    __tablename__ = "courier_ledger_entries"
    __table_args__ = (
        Index("uq_ledger_payout_month", "courier_id", "payout_month", unique=True,
              postgresql_where=sa_text("entry_type = 'payout'"), sqlite_where=sa_text("entry_type = 'payout'")),
    )

    id = mapped_column(Integer, primary_key=True)
    courier_id = mapped_column(ForeignKey("users.id"), nullable=False)
    earning_id = mapped_column(
        ForeignKey("courier_earnings.id"),
        unique=True,
        nullable=True,
    )
    entry_type = mapped_column(String, nullable=False)  # earning | failed_delivery | payout | correction
    amount_kobo = mapped_column(Integer, nullable=False)
    currency = mapped_column(String, nullable=False, default="NGN")
    description = mapped_column(String, nullable=False)
    order_id = mapped_column(ForeignKey("orders.id"), nullable=True)
    payout_month = mapped_column(String(7), nullable=True)  # "YYYY-MM" for payout entries
    transfer_reference = mapped_column(String(100), nullable=True)
    recorded_by = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class PasswordResetCode(Base):
    __tablename__ = "password_reset_codes"

    id = mapped_column(Integer, primary_key=True)
    user_id = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    code_hash = mapped_column(String, nullable=False)
    expires_at = mapped_column(DateTime, nullable=False)
    attempts = mapped_column(Integer, nullable=False, default=0)
    used_at = mapped_column(DateTime, nullable=True)
    created_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class Medicine(Base):
    """Master catalog entry, managed by admins only."""

    __tablename__ = "medicines"
    __table_args__ = (
        UniqueConstraint("name", "strength", "dosage_form", name="uq_medicine_identity"),
    )

    id = mapped_column(Integer, primary_key=True)
    name = mapped_column(String, nullable=False, index=True)
    generic_name = mapped_column(String, nullable=True)
    category = mapped_column(String, nullable=False, default="General")
    strength = mapped_column(String, nullable=False, default="")
    dosage_form = mapped_column(String, nullable=False, default="")
    description = mapped_column(String, nullable=True)
    pack = mapped_column(String(60), nullable=True)  # e.g. "Pack of 10 tablets"
    # Fail-safe: prescription required unless an admin explicitly says otherwise.
    requires_prescription = mapped_column(Boolean, nullable=False, default=True)
    is_active = mapped_column(Boolean, nullable=False, default=True)
    created_at = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class PharmacyInventory(Base):
    __tablename__ = "pharmacy_inventory"
    __table_args__ = (
        UniqueConstraint("pharmacy_id", "medicine_id", name="uq_inventory_pharmacy_medicine"),
        CheckConstraint("price_kobo > 0", name="ck_inventory_price_positive"),
        CheckConstraint("stock_quantity >= 0", name="ck_inventory_stock_non_negative"),
    )

    id = mapped_column(Integer, primary_key=True)
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=False, index=True)
    medicine_id = mapped_column(ForeignKey("medicines.id"), nullable=False, index=True)
    price_kobo = mapped_column(Integer, nullable=False)
    stock_quantity = mapped_column(Integer, nullable=False, default=0)
    is_available = mapped_column(Boolean, nullable=False, default=True)
    updated_at = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class MedicineAudit(Base):
    """Who changed a safety-relevant medicine field, and when."""

    __tablename__ = "medicine_audits"

    id = mapped_column(Integer, primary_key=True)
    medicine_id = mapped_column(ForeignKey("medicines.id"), nullable=False, index=True)
    changed_by = mapped_column(ForeignKey("users.id"), nullable=False)
    field = mapped_column(String, nullable=False)
    old_value = mapped_column(String, nullable=True)
    new_value = mapped_column(String, nullable=True)
    created_at = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class AdminAuditLog(Base):
    """Append-only record of admin actions. Never updated or deleted."""

    __tablename__ = "admin_audit_log"

    id = mapped_column(Integer, primary_key=True)
    created_at = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True
    )
    admin_id = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    admin_email = mapped_column(String, nullable=False)
    action = mapped_column(String, nullable=False, index=True)
    target_type = mapped_column(String, nullable=True)
    target_id = mapped_column(Integer, nullable=True)
    summary = mapped_column(String, nullable=False, default="")
    details = mapped_column(String, nullable=True)  # small JSON object, redacted
    ip = mapped_column(String, nullable=True)


class AdminTotp(Base):
    """Authenticator-app enrolment for one admin account."""

    __tablename__ = "admin_totp"

    id = mapped_column(Integer, primary_key=True)
    user_id = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    secret_encrypted = mapped_column(String, nullable=False)
    enabled = mapped_column(Boolean, nullable=False, default=False)
    last_step = mapped_column(Integer, nullable=False, default=0)  # replay guard
    failed_attempts = mapped_column(Integer, nullable=False, default=0)
    locked_until = mapped_column(DateTime, nullable=True)
    created_at = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    enabled_at = mapped_column(DateTime, nullable=True)


class AdminRecoveryCode(Base):
    __tablename__ = "admin_recovery_codes"

    id = mapped_column(Integer, primary_key=True)
    user_id = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    code_hash = mapped_column(String, nullable=False)
    used_at = mapped_column(DateTime, nullable=True)


class Contract(Base):
    """A version of the partner contract. The text never changes after creation;
    only `active` may flip. Exactly one version per role is active."""

    __tablename__ = "contracts"
    __table_args__ = (
        UniqueConstraint("role", "version", name="uq_contract_role_version"),
        Index("uq_contract_one_active_per_role", "role", unique=True,
              postgresql_where=sa_text("active"), sqlite_where=sa_text("active = 1")),
    )

    id = mapped_column(Integer, primary_key=True)
    role = mapped_column(String, nullable=False)  # "pharmacist" | "courier"
    version = mapped_column(Integer, nullable=False)
    text = mapped_column(Text, nullable=False)
    text_sha256 = mapped_column(String(64), nullable=False)
    active = mapped_column(Boolean, nullable=False, default=False)
    created_by = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class ContractSignature(Base):
    """Append-only evidence that a partner accepted an exact contract text."""

    __tablename__ = "contract_signatures"
    __table_args__ = (UniqueConstraint("user_id", "contract_id", name="uq_signature_user_contract"),)

    id = mapped_column(Integer, primary_key=True)
    user_id = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    contract_id = mapped_column(ForeignKey("contracts.id"), nullable=False)
    text_sha256 = mapped_column(String(64), nullable=False)
    signed_name = mapped_column(String, nullable=False)
    method = mapped_column(String, nullable=False)  # "electronic" | "paper"
    signed_at = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    ip = mapped_column(String, nullable=True)
    user_agent = mapped_column(String, nullable=True)
    document_reference = mapped_column(String, nullable=True)
    recorded_by = mapped_column(ForeignKey("users.id"), nullable=True)  # admin, for paper


@event.listens_for(ContractSignature, "before_update")
@event.listens_for(ContractSignature, "before_delete")
def _signatures_are_append_only(mapper, connection, target):
    raise ValueError("Contract signatures cannot be changed or deleted")


@event.listens_for(Contract, "before_delete")
def _contracts_are_kept(mapper, connection, target):
    raise ValueError("Contract versions cannot be deleted")


@event.listens_for(Contract, "before_update")
def _contract_text_is_frozen(mapper, connection, target):
    from sqlalchemy import inspect as sa_inspect

    state = sa_inspect(target)
    for column in ("role", "version", "text", "text_sha256", "created_at", "created_by"):
        if state.attrs[column].history.has_changes():
            raise ValueError("A contract version's text cannot be edited; add a new version")


class State(Base):
    __tablename__ = "states"

    id = mapped_column(Integer, primary_key=True)  # stable ids from app/data/locations
    name = mapped_column(String(60), nullable=False, unique=True)


class Lga(Base):
    __tablename__ = "lgas"
    __table_args__ = (UniqueConstraint("state_id", "name", name="uq_lga_state_name"),)

    id = mapped_column(Integer, primary_key=True)
    state_id = mapped_column(ForeignKey("states.id"), nullable=False, index=True)
    name = mapped_column(String(80), nullable=False)


class Town(Base):
    __tablename__ = "towns"
    __table_args__ = (UniqueConstraint("lga_id", "normalised_name", name="uq_town_lga_name"),)

    id = mapped_column(Integer, primary_key=True)
    lga_id = mapped_column(ForeignKey("lgas.id"), nullable=False, index=True)
    name = mapped_column(String(80), nullable=False)
    normalised_name = mapped_column(String(80), nullable=False, index=True)
    search_name = mapped_column(String(80), nullable=True)  # accents removed, for search only
    source = mapped_column(String(10), nullable=False, default="osm")  # "osm" | "admin"
    active = mapped_column(Boolean, nullable=False, default=True)
    lat = mapped_column(Float, nullable=True)
    lng = mapped_column(Float, nullable=True)


class PayoutAccount(Base):
    """Where a pharmacy (Paystack subaccount) or courier (transfer recipient) is paid.

    The full account number is never stored for an active account (Paystack
    holds it). It is kept encrypted only while a change waits for admin
    approval, then wiped. At most one active account per owner.
    """

    __tablename__ = "payout_accounts"
    __table_args__ = tuple(
        Index(f"uq_payout_{col.split('_')[0]}_{st}", col, unique=True,
              postgresql_where=sa_text(f"status = '{st}' AND {col} IS NOT NULL"),
              sqlite_where=sa_text(f"status = '{st}' AND {col} IS NOT NULL"))
        for col in ("pharmacy_id", "courier_user_id") for st in ("active", "pending_approval")
    )

    id = mapped_column(Integer, primary_key=True)
    owner_type = mapped_column(String(10), nullable=False)  # "pharmacy" | "courier"
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=True, index=True)
    courier_user_id = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    bank_code = mapped_column(String(20), nullable=False)
    bank_name = mapped_column(String(120), nullable=False)
    account_name = mapped_column(String(200), nullable=False)
    account_last4 = mapped_column(String(4), nullable=False)
    account_fingerprint = mapped_column(String(64), nullable=False)  # HMAC of bank code + number
    account_holder = mapped_column(String(10), nullable=False, default="personal")
    settlement_schedule = mapped_column(String(10), nullable=True)
    status = mapped_column(String(20), nullable=False)  # active | pending_approval | rejected | superseded
    paystack_subaccount_code = mapped_column(String(60), nullable=True)
    paystack_recipient_code = mapped_column(String(60), nullable=True)
    pending_account_number_enc = mapped_column(Text, nullable=True)
    requested_by = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_by = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at = mapped_column(DateTime, nullable=True)
    rejection_reason = mapped_column(String(300), nullable=True)
    created_at = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class PayoutAccountEvent(Base):
    """Append-only history: who changed which payout account, old and new last four."""

    __tablename__ = "payout_account_events"

    id = mapped_column(Integer, primary_key=True)
    payout_account_id = mapped_column(ForeignKey("payout_accounts.id"), nullable=False, index=True)
    actor_id = mapped_column(ForeignKey("users.id"), nullable=False)
    actor_role = mapped_column(String(20), nullable=False)
    action = mapped_column(String(30), nullable=False)  # created | change_requested | approved | rejected
    old_last4 = mapped_column(String(4), nullable=True)
    new_last4 = mapped_column(String(4), nullable=True)
    created_at = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


@event.listens_for(PayoutAccountEvent, "before_update")
@event.listens_for(PayoutAccountEvent, "before_delete")
def _payout_events_are_append_only(mapper, connection, target):
    raise ValueError("Payout account history cannot be changed or deleted")


@event.listens_for(CourierLedgerEntry, "before_update")
@event.listens_for(CourierLedgerEntry, "before_delete")
def _ledger_is_append_only(mapper, connection, target):
    raise ValueError("Courier ledger entries cannot be changed or deleted")


class TownRequest(Base):
    """'My town isn't listed' (#10 section 4). The typed name is only a request
    for an admin; it is never used for orders or coverage."""

    __tablename__ = "town_requests"

    id = mapped_column(Integer, primary_key=True)
    user_id = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    lga_id = mapped_column(ForeignKey("lgas.id"), nullable=False)
    name = mapped_column(String(80), nullable=False)
    status = mapped_column(String(10), nullable=False, default="pending")  # pending | added | rejected
    town_id = mapped_column(ForeignKey("towns.id"), nullable=True)  # set when an admin resolves it
    resolved_by = mapped_column(ForeignKey("users.id"), nullable=True)
    resolved_at = mapped_column(DateTime, nullable=True)
    created_at = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class PharmacyOpenEvent(Base):
    """Append-only: who opened or closed a pharmacy, and when."""

    __tablename__ = "pharmacy_open_events"

    id = mapped_column(Integer, primary_key=True)
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=False, index=True)
    actor_id = mapped_column(ForeignKey("users.id"), nullable=False)
    actor_role = mapped_column(String(20), nullable=False)
    action = mapped_column(String(20), nullable=False)  # open | close | hours
    auto_close_time = mapped_column(Time, nullable=True)
    created_at = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


@event.listens_for(PharmacyOpenEvent, "before_update")
@event.listens_for(PharmacyOpenEvent, "before_delete")
def _open_events_are_append_only(mapper, connection, target):
    raise ValueError("Opening history cannot be changed or deleted")


class WaitlistEntry(Base):
    """'Tell me when you arrive' (#8 section 2). Never returned by a public
    endpoint. The contact is kept only with consent, encrypted at rest, and
    matched by a keyed fingerprint so duplicates are ignored without
    decrypting."""

    __tablename__ = "waitlist_entries"
    __table_args__ = (
        Index("uq_waitlist_place_contact", "place_key", "contact_fp", unique=True,
              postgresql_where=sa_text("contact_fp IS NOT NULL"),
              sqlite_where=sa_text("contact_fp IS NOT NULL")),
        Index("ix_waitlist_place", "place_key"),
    )

    id = mapped_column(Integer, primary_key=True)
    state_id = mapped_column(ForeignKey("states.id"), nullable=False)
    lga_id = mapped_column(ForeignKey("lgas.id"), nullable=False)
    town_id = mapped_column(ForeignKey("towns.id"), nullable=True)  # null when not listed
    typed_town = mapped_column(String(80), nullable=True)  # "My town isn't listed"
    place_key = mapped_column(String(120), nullable=False)  # t:<town_id> or n:<lga_id>:<key>
    role = mapped_column(String(10), nullable=True)  # patient | pharmacy | rider
    contact_type = mapped_column(String(5), nullable=True)  # phone | email
    contact_enc = mapped_column(Text, nullable=True)
    contact_fp = mapped_column(String(64), nullable=True)
    created_at = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
