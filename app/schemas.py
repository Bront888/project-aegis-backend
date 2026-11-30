from pydantic import BaseModel, ConfigDict, Field, field_validator
from datetime import date, datetime


class UserCreate(BaseModel):
    full_name: str
    email: str
    phone_number: str
    password: str
    profile_picture: str | None = None
    # Contract update #10: picked from /locations lists (all three or none).
    state_id: int | None = None
    lga_id: int | None = None
    town_id: int | None = None


class UserLogin(BaseModel):
    email: str
    password: str
    # Kept optional for backwards compatibility with existing clients.
    # Authentication is based on email/password; the database remains the
    # authoritative source for the user's role.
    role: str | None = None


class UserUpdate(BaseModel):
    full_name: str | None = None
    phone_number: str | None = None
    date_of_birth: date | None = None
    residential_address: str | None = None
    profile_picture: str | None = None
    # Contract update #10: picked from /locations lists (all three or none).
    state_id: int | None = None
    lga_id: int | None = None
    town_id: int | None = None


class UserResponse(BaseModel):
    id: int
    full_name: str
    email: str
    phone_number: str
    role: str
    date_of_birth: date | None = None
    residential_address: str | None = None
    profile_picture: str | None = None
    # Only set for pharmacists/couriers on GET /users/me:
    # "pending" | "verified" | "rejected"
    verification_status: str | None = None
    rejection_reason: str | None = None
    # Pharmacists and couriers only: has the active partner contract been signed?
    contract_signed: bool | None = None
    # The user's own town (#10): {id, name, lga:{id,name}, state:{id,name}}.
    # Only on the user's own responses.
    location: dict | None = None

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str


class LoginResponse(UserResponse):
    # Always present for non-admin accounts. For an admin who still owes the
    # second step they are absent and one of the flags below is set.
    access_token: str | None = None
    token_type: str | None = None
    refresh_token: str | None = None
    requires_2fa: bool | None = None
    challenge_token: str | None = None
    expires_in: int | None = None
    mfa_setup_required: bool | None = None


class TwoFactorVerify(BaseModel):
    challenge_token: str = Field(min_length=10, max_length=2000)
    code: str = Field(min_length=6, max_length=20)


class TwoFactorCode(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class TwoFactorPasswordCode(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=6, max_length=20)


class TwoFactorSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str
    issuer: str


class TwoFactorEnableResponse(BaseModel):
    recovery_codes: list[str]
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TwoFactorStatus(BaseModel):
    enabled: bool
    recovery_codes_remaining: int


class RecoveryCodesResponse(BaseModel):
    recovery_codes: list[str]


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    email: str
    code: str
    new_password: str = Field(min_length=8, max_length=128)


class MessageOnly(BaseModel):
    message: str


class RefreshRequest(BaseModel):
    refresh_token: str


class RefreshResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class MedicineOrder(BaseModel):
    medicine_name: str
    quantity: int
    pharmacy_id: int


class OrderItemOut(BaseModel):
    medicine_id: int
    medicine_name: str
    unit_price_kobo: int
    quantity: int


class OrderResponse(BaseModel):
    id: int
    medicine_name: str
    quantity: int
    status: str
    prescription_required: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None

    # Additive fields for catalog (checkout) orders. Which of them are
    # filled depends on who is asking; see app/order_view.py.
    delivery_address: str | None = None
    patient_phone: str | None = None  # assigned courier, delivery in progress only
    delivery_town: str | None = None
    delivery_town_id: int | None = None
    # Patient only, while the order is being prepared or delivered (#3 section 6).
    delivery_code: str | None = None
    delivery_failed_reason: str | None = None
    items: list[OrderItemOut] | None = None
    subtotal_kobo: int | None = None
    service_fee_kobo: int | None = None
    delivery_fee_kobo: int | None = None
    total_kobo: int | None = None
    prescription_review: str | None = None
    payment_allowed: bool | None = None
    # True once a payment for this order succeeded. Patient, the order's
    # pharmacy and admins only (so the pharmacist knows when to prepare it).
    paid: bool | None = None
    commission_kobo: int | None = None
    pharmacy_payout_kobo: int | None = None

    model_config = ConfigDict(from_attributes=True)


class OrderTransition(BaseModel):
    status: str


class AdminOrderDetailResponse(BaseModel):
    id: int
    patient_id: int
    patient_name: str
    pharmacy_id: int
    pharmacy_name: str
    courier_id: int | None = None
    courier_name: str | None = None
    medicine_name: str
    quantity: int
    status: str
    prescription_required: bool = False
    payment_id: int | None = None
    payment_amount_kobo: int | None = None
    payment_currency: str | None = None
    payment_status: str | None = None
    payment_provider: str | None = None
    payment_provider_reference: str | None = None
    # Catalog orders (additive)
    delivery_address: str | None = None
    delivery_town: str | None = None
    delivery_town_id: int | None = None
    subtotal_kobo: int | None = None
    service_fee_kobo: int | None = None
    delivery_fee_kobo: int | None = None
    total_kobo: int | None = None
    commission_kobo: int | None = None
    pharmacy_payout_kobo: int | None = None
    courier_payout_kobo: int | None = None
    items: list["OrderItemOut"] | None = None  # catalog orders only (25 Nov)
    paid: bool | None = None                    # catalog orders only (25 Nov)


class AdminPaymentLedgerItem(BaseModel):
    id: int
    order_id: int
    patient_id: int
    patient_name: str
    medicine_name: str
    amount_kobo: int
    currency: str
    status: str
    provider: str | None = None
    provider_reference: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MessageResponse(BaseModel):
    message: str


class PharmacyCreate(BaseModel):
    name: str
    # Legacy free text; refused once REQUIRE_TOWN_IDS is on (use the ids).
    city: str | None = None
    street_address: str | None = Field(None, max_length=300)
    # Contract update #10: picked from /locations lists (all three or none).
    state_id: int | None = None
    lga_id: int | None = None
    town_id: int | None = None


class PharmacyUpdate(BaseModel):
    name: str
    city: str | None = None
    street_address: str | None = Field(None, max_length=300)
    # Contract update #10: picked from /locations lists (all three or none).
    state_id: int | None = None
    lga_id: int | None = None
    town_id: int | None = None


class PharmacyResponse(BaseModel):
    id: int
    name: str
    city: str
    street_address: str | None = None
    state_id: int | None = None
    lga_id: int | None = None
    town_id: int | None = None
    is_open: bool = True

    model_config = ConfigDict(from_attributes=True)


class PharmacistCreate(BaseModel):
    full_name: str
    email: str
    phone_number: str
    password: str
    date_of_birth: date
    residential_address: str
    profile_picture: str | None = None
    pcn_number: str
    license_number: str
    license_expiry_date: date
    professional_document: str
    government_id_type: str
    government_id_number: str
    government_id_document: str
    pharmacy_id: int
    professional_position: str
    emergency_contact_name: str
    emergency_contact_relationship: str
    emergency_contact_phone: str
    # Contract update #10: picked from /locations lists (all three or none).
    state_id: int | None = None
    lga_id: int | None = None
    town_id: int | None = None


class CourierCreate(BaseModel):
    full_name: str
    email: str
    phone_number: str
    password: str
    date_of_birth: date
    residential_address: str
    profile_picture: str | None = None
    government_id_type: str
    government_id_number: str
    government_id_document: str
    profile_document: str
    vehicle_type: str
    vehicle_registration_number: str
    driver_license_number: str
    driver_license_expiry_date: date
    driver_license_document: str
    delivery_coverage_area: str
    emergency_contact_name: str
    emergency_contact_relationship: str
    emergency_contact_phone: str
    # Contract update #10: picked from /locations lists (all three or none).
    state_id: int | None = None
    lga_id: int | None = None
    town_id: int | None = None


class ProfessionalVerificationReject(BaseModel):
    rejection_reason: str = Field(min_length=1)


class ProfessionalVerificationAuditResponse(BaseModel):
    id: int
    professional_user_id: int
    professional_role: str
    previous_status: str
    new_status: str
    performed_by: int
    created_at: datetime
    rejection_reason: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ContractStatus(BaseModel):
    signed: bool
    contract_version: int | None = None
    signed_at: datetime | None = None
    method: str | None = None
    document_reference: str | None = None


class PharmacistVerificationSummary(BaseModel):
    user_id: int
    full_name: str
    email: str
    phone_number: str
    profile_picture: str | None = None
    pharmacy_id: int
    professional_position: str
    verification_status: str
    contract: ContractStatus | None = None
    location: dict | None = None  # applicant's stated town (#10); admins only


class PharmacistVerificationDetail(PharmacistVerificationSummary):
    date_of_birth: date | None = None
    residential_address: str | None = None
    pcn_number: str
    license_number: str
    license_expiry_date: date
    professional_document: str
    government_id_type: str
    government_id_number: str
    government_id_document: str
    emergency_contact_name: str
    emergency_contact_relationship: str
    emergency_contact_phone: str


class CourierVerificationSummary(BaseModel):
    user_id: int
    full_name: str
    email: str
    phone_number: str
    profile_picture: str | None = None
    vehicle_type: str
    delivery_coverage_area: str
    verification_status: str
    contract: ContractStatus | None = None
    location: dict | None = None  # applicant's stated town (#10); admins only


class CourierProfileResponse(BaseModel):
    user_id: int
    full_name: str
    email: str
    phone_number: str
    date_of_birth: date | None = None
    residential_address: str | None = None
    profile_picture: str | None = None
    government_id_type: str
    vehicle_type: str
    vehicle_registration_number: str
    driver_license_number: str
    driver_license_expiry_date: date
    delivery_coverage_area: str
    emergency_contact_name: str
    emergency_contact_relationship: str
    emergency_contact_phone: str
    verification_status: str


class AdminCourierSummary(BaseModel):
    user_id: int
    full_name: str
    email: str
    phone_number: str
    vehicle_type: str
    delivery_coverage_area: str
    verification_status: str
    active_order_count: int


class CourierVerificationDetail(CourierVerificationSummary):
    date_of_birth: date | None = None
    residential_address: str | None = None
    government_id_type: str
    government_id_number: str
    government_id_document: str
    profile_document: str
    vehicle_registration_number: str
    driver_license_number: str
    driver_license_expiry_date: date
    driver_license_document: str
    emergency_contact_name: str
    emergency_contact_relationship: str
    emergency_contact_phone: str


class AdminCourierOperationalOrder(BaseModel):
    id: int
    patient_id: int
    patient_name: str
    pharmacy_id: int
    pharmacy_name: str
    medicine_name: str
    quantity: int
    status: str


class AdminCourierOperationsDetail(CourierVerificationDetail):
    active_order_count: int
    active_orders: list[AdminCourierOperationalOrder]
    verification_history: list[ProfessionalVerificationAuditResponse]


class PrescriptionCreate(BaseModel):
    order_id: int
    document_reference: str


class PrescriptionResponse(BaseModel):
    id: int
    patient_id: int
    order_id: int
    document_reference: str
    status: str
    submitted_at: datetime
    reviewed_at: datetime | None = None
    reviewed_by: int | None = None
    review_notes: str | None = None

    model_config = ConfigDict(from_attributes=True)


class PrescriptionReview(BaseModel):
    status: str
    review_notes: str | None = None


class CareUpdateCreate(BaseModel):
    patient_id: int
    title: str
    message: str


class CareUpdateResponse(BaseModel):
    id: int
    patient_id: int
    title: str
    message: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaymentCreate(BaseModel):
    # Legacy field, in naira. Ignored for catalog orders (the server uses the
    # order's total); if sent it must equal that total or the call is refused.
    amount: int | float | None = None
    idempotency_key: str | None = None


class PaymentResponse(BaseModel):
    id: int
    order_id: int
    patient_id: int
    amount_kobo: int
    currency: str
    status: str
    provider: str | None = None
    provider_reference: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaymentInitializationResponse(PaymentResponse):
    authorization_url: str
    access_code: str


class PaymentConfirmation(BaseModel):
    provider_reference: str


class PaymentReconciliationResponse(BaseModel):
    payment_id: int
    provider_reference: str
    local_status: str
    provider_status: str
    local_amount_kobo: int
    provider_amount_kobo: int | None
    reference_match: bool
    amount_match: bool
    status_match: bool
    has_discrepancy: bool


class PharmacyAdminPharmacist(BaseModel):
    user_id: int
    full_name: str
    email: str
    phone_number: str
    professional_position: str
    verification_status: str


class PharmacyAdminDetail(BaseModel):
    id: int
    name: str
    city: str
    pharmacists: list[PharmacyAdminPharmacist]

class CourierEarningResponse(BaseModel):
    id: int
    order_id: int
    medicine_name: str
    amount_kobo: int
    currency: str
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CourierEarningsSummary(BaseModel):
    available_balance_kobo: int
    pending_earnings_kobo: int
    total_earned_kobo: int
    currency: str
    recent_earnings: list[CourierEarningResponse]


class CheckoutItem(BaseModel):
    medicine_id: int = Field(ge=1)
    quantity: int = Field(ge=1, le=1000)


class CheckoutRequest(BaseModel):
    pharmacy_id: int = Field(ge=1)
    delivery_address: str = Field(min_length=10, max_length=300)
    # Checked against the pharmacy's service areas. No length rule here on
    # purpose: a validation error would echo the input; the server answers
    # with one fixed message instead.
    delivery_town: str | None = None
    # Contract update #10: the listed town id (replaces delivery_town).
    delivery_town_id: int | None = Field(None, ge=1)
    items: list[CheckoutItem] = Field(min_length=1, max_length=200)

    @field_validator("delivery_address")
    @classmethod
    def _clean_address(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 10:
            raise ValueError("delivery_address is too short")
        if any(ord(ch) < 32 for ch in value):
            raise ValueError("delivery_address contains control characters")
        return value

    @field_validator("items")
    @classmethod
    def _unique_items(cls, items):
        ids = [i.medicine_id for i in items]
        if len(ids) != len(set(ids)):
            raise ValueError("each medicine may appear once; combine quantities")
        return items
