import os
import re
from dotenv import load_dotenv

load_dotenv()


SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY environment variable must be set")


ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30")
)

REFRESH_TOKEN_EXPIRE_DAYS = int(
    os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "14")
)


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:///./aegis.db"
)


# SQLAlchemy defaults standard PostgreSQL URLs to psycopg2.
# The deployment uses psycopg (v3), so normalize all common
# PostgreSQL URL forms to the psycopg v3 dialect.

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgres://",
        "postgresql+psycopg://",
        1
    )

elif DATABASE_URL.startswith("postgresql+psycopg2://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql+psycopg2://",
        "postgresql+psycopg://",
        1
    )

elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://",
        "postgresql+psycopg://",
        1
    )


PAYSTACK_SECRET_KEY = os.getenv(
    "PAYSTACK_SECRET_KEY",
    ""
)

# Deployment environment. Defaults to "production" so that a missing
# variable never weakens a safety check. Allowed: production, staging,
# development, test.
APP_ENV = os.getenv("APP_ENV", "production").strip().lower()

_ALLOWED_APP_ENVS = {"production", "staging", "development", "test"}


def validate_environment(app_env: str, paystack_key: str) -> None:
    """Refuse unsafe combinations at start-up.

    A live Paystack key (sk_live_...) is only allowed in production, so a
    staging or local deployment can never move real money. The key itself
    is never included in the error message.
    """
    if app_env not in _ALLOWED_APP_ENVS:
        raise RuntimeError(
            "APP_ENV must be one of: "
            + ", ".join(sorted(_ALLOWED_APP_ENVS))
        )
    if app_env != "production" and (paystack_key or "").startswith("sk_live_"):
        raise RuntimeError(
            "A live Paystack key is not allowed when APP_ENV is "
            f"'{app_env}'. Use an sk_test_ key."
        )


validate_environment(APP_ENV, PAYSTACK_SECRET_KEY)


# ---- Service areas (contract update #8) ----
# Checkout must name a town the pharmacy serves. Off by default outside
# production so older app builds keep working; production refuses to start
# with it switched off.
_require_town_raw = os.getenv("REQUIRE_DELIVERY_TOWN")
REQUIRE_DELIVERY_TOWN = (
    APP_ENV == "production" if _require_town_raw is None
    else _require_town_raw.strip().lower() == "true"
)
if APP_ENV == "production" and not REQUIRE_DELIVERY_TOWN:
    raise RuntimeError("REQUIRE_DELIVERY_TOWN must be true in production")

# Public read endpoints (catalog, coverage): requests per IP per minute.
PUBLIC_READS_PER_MINUTE = int(os.getenv("PUBLIC_READS_PER_MINUTE", "120"))


# Comma-separated list of browser origins allowed to call the API
# (website, local dev). Example:
# CORS_ALLOW_ORIGINS=https://osbront.com,https://www.osbront.com,http://localhost:3000
CORS_ALLOW_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOW_ORIGINS",
        "http://localhost:3000,http://localhost:5173",
    ).split(",")
    if origin.strip()
]


# File uploads (sign-up documents, profile pictures).
# "local" writes to UPLOAD_DIR (development/tests only: container disks are
# wiped on redeploy). "supabase" uses a PRIVATE Supabase Storage bucket.
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "./uploads")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024)))
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "osbront-documents")


# Email. "disabled" (default) sends nothing and never logs secrets;
# "console" logs the message INCLUDING reset codes (development only);
# "resend" sends through Resend (needs a verified sending domain).
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "disabled")
EMAIL_FROM = os.getenv("EMAIL_FROM", "OSBRONT <no-reply@localhost>")
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
PASSWORD_RESET_CODE_MINUTES = int(os.getenv("PASSWORD_RESET_CODE_MINUTES", "15"))


# Dashboard day buckets use a fixed UTC offset (Nigeria: UTC+1, no DST).
STATS_UTC_OFFSET_HOURS = int(os.getenv("STATS_UTC_OFFSET_HOURS", "1"))


# ---- Checkout money rules (integer kobo; override per environment) ----
# Frozen on each order at checkout, so changing these never alters an
# existing order. Values marked "placeholder" await the owner's decision.
def _int_env(name: str, default: int, minimum: int = 0) -> int:
    value = int(os.getenv(name, str(default)))
    if value < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}")
    return value


SERVICE_FEE_BASE_KOBO = _int_env("SERVICE_FEE_BASE_KOBO", 19_990)
SERVICE_FEE_STEP_KOBO = _int_env("SERVICE_FEE_STEP_KOBO", 10_000)
SERVICE_FEE_STEP_SIZE_KOBO = _int_env("SERVICE_FEE_STEP_SIZE_KOBO", 1_000_000, 1)
MIN_ORDER_SUBTOTAL_KOBO = _int_env("MIN_ORDER_SUBTOTAL_KOBO", 200_000)
DELIVERY_FEE_KOBO = _int_env("DELIVERY_FEE_KOBO", 60_000)  # placeholder
COURIER_DELIVERY_SHARE_KOBO = _int_env("COURIER_DELIVERY_SHARE_KOBO", 45_000)  # placeholder
COMMISSION_DEFAULT_BPS = _int_env("COMMISSION_DEFAULT_BPS", 700)  # placeholder
if COMMISSION_DEFAULT_BPS > 10_000 or COURIER_DELIVERY_SHARE_KOBO > DELIVERY_FEE_KOBO:
    raise RuntimeError("Invalid commission or courier share configuration")

# Cart limits and anti-hoarding (stock is reserved at checkout).
MAX_CART_LINES = _int_env("MAX_CART_LINES", 30, 1)
MAX_LINE_QUANTITY = _int_env("MAX_LINE_QUANTITY", 20, 1)
MAX_OPEN_UNPAID_ORDERS = _int_env("MAX_OPEN_UNPAID_ORDERS", 3, 1)
ORDER_APPROVAL_EXPIRY_MINUTES = _int_env("ORDER_APPROVAL_EXPIRY_MINUTES", 120, 1)  # placeholder
ORDER_PAYMENT_EXPIRY_MINUTES = _int_env("ORDER_PAYMENT_EXPIRY_MINUTES", 60, 1)  # placeholder

# Until launch, orders created with the old free-text endpoint (no server
# price) can still be paid with a client-sent amount. Set to "false" at
# launch: unpriced orders then cannot be paid at all.
ALLOW_LEGACY_UNPRICED_PAYMENTS = (
    os.getenv("ALLOW_LEGACY_UNPRICED_PAYMENTS", "true").strip().lower() == "true"
)


# ---- Admin two-step sign-in (TOTP) ----
ADMIN_2FA_REQUIRED = os.getenv("ADMIN_2FA_REQUIRED", "true").strip().lower() == "true"
ADMIN_2FA_CHALLENGE_SECONDS = 300
ADMIN_2FA_SETUP_TOKEN_MINUTES = 15
ADMIN_2FA_MAX_FAILURES = 5
ADMIN_2FA_LOCK_MINUTES = 15
# Fernet key (urlsafe base64, 32 bytes) protecting TOTP secrets at rest.
# Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# Required in production; staging/dev derive one from SECRET_KEY.
TOTP_ENCRYPTION_KEY = os.getenv("TOTP_ENCRYPTION_KEY", "").strip()
if APP_ENV == "production" and ADMIN_2FA_REQUIRED and not TOTP_ENCRYPTION_KEY:
    raise RuntimeError("TOTP_ENCRYPTION_KEY must be set in production")

# ---- Partner contracts ----
# When true, a pharmacist or courier application cannot be approved until the
# applicant has signed the active contract for their role. Fails closed: with
# no active contract, nobody can be approved.
PARTNER_CONTRACT_REQUIRED = os.getenv("PARTNER_CONTRACT_REQUIRED", "true").strip().lower() == "true"
CONTRACT_MIN_CHARS = 200
CONTRACT_MAX_CHARS = 100_000
CONTRACT_DRAFT_PREFIX = "DRAFT, NOT FOR SIGNING"

# ---- Locations from the list (contract update #10) ----
# When true, every location is a state/LGA/town id and the free-text town
# fields of #8 are refused. Production refuses to start with it off.
_require_ids_raw = os.getenv("REQUIRE_TOWN_IDS")
REQUIRE_TOWN_IDS = (
    APP_ENV == "production" if _require_ids_raw is None
    else _require_ids_raw.strip().lower() == "true"
)
if APP_ENV == "production" and not REQUIRE_TOWN_IDS:
    raise RuntimeError("REQUIRE_TOWN_IDS must be true in production")

# ---- Payout accounts (#3 section 4) ----
# When true, a pharmacy without an active payout account is hidden from the
# catalog and coverage and cannot take orders. Production refuses to start
# with it off.
_require_payout_raw = os.getenv("REQUIRE_PAYOUT_ACCOUNT")
REQUIRE_PAYOUT_ACCOUNT = (
    APP_ENV == "production" if _require_payout_raw is None
    else _require_payout_raw.strip().lower() == "true"
)
if APP_ENV == "production" and not REQUIRE_PAYOUT_ACCOUNT:
    raise RuntimeError("REQUIRE_PAYOUT_ACCOUNT must be true in production")
PAYOUT_RESOLVE_PER_HOUR = int(os.getenv("PAYOUT_RESOLVE_PER_HOUR", "10"))
# Owner alert for every payout-account change (last four digits only).
OWNER_ALERT_EMAIL = os.getenv("OWNER_ALERT_EMAIL", "").strip()
COMMISSION_MAX_BPS = 3000

# Where Paystack sends the patient after paying (the website's return page,
# e.g. https://osbront.com/payment/return). https only; unset keeps
# Paystack's dashboard setting. Set by the owner, never by a client.
_callback = os.getenv("PAYSTACK_CALLBACK_URL", "").strip()
if _callback and not (_callback.startswith("https://") or _callback.startswith("http://localhost")):
    raise RuntimeError("PAYSTACK_CALLBACK_URL must be https")
PAYSTACK_CALLBACK_URL = _callback

# ---- Minimum supported app version (GET /app/min-version) ----
# Oldest mobile build still supported, per platform. Raise by changing the
# environment variable (no code change). Strict X.Y.Z so a typo cannot lock
# every user out: a bad value stops the server from starting, and Render
# keeps the previous version running.
_SEMVER = re.compile(r"^(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})$")


def _min_version(name: str) -> str:
    value = os.getenv(name, "1.0.0").strip()
    if not _SEMVER.match(value):
        raise RuntimeError(f"{name} must look like 1.2.3")
    return value


MIN_APP_VERSION_ANDROID = _min_version("MIN_APP_VERSION_ANDROID")
MIN_APP_VERSION_IOS = _min_version("MIN_APP_VERSION_IOS")

# ---- Waiting list "Tell me when you arrive" (#8 section 2) ----
# Bot check: Cloudflare Turnstile. Unset: the waiting list answers 503 in
# production (fails closed) and skips the check elsewhere. Cloudflare's
# public test secrets (always pass / always fail) are refused in production.
TURNSTILE_SECRET_KEY = os.getenv("TURNSTILE_SECRET_KEY", "").strip()
if APP_ENV == "production" and TURNSTILE_SECRET_KEY.startswith(("1x0000", "2x0000", "3x0000")):
    raise RuntimeError("TURNSTILE_SECRET_KEY is a Cloudflare test key")
WAITLIST_PER_HOUR = int(os.getenv("WAITLIST_PER_HOUR", "5"))  # per IP, placeholder
WAITLIST_RETENTION_DAYS = int(os.getenv("WAITLIST_RETENTION_DAYS", "365"))  # placeholder
# Admin accounts (by email) allowed to export waiting-list contacts.
# Empty: nobody can export.
OWNER_ADMIN_EMAILS = frozenset(
    e.strip().lower() for e in os.getenv("OWNER_ADMIN_EMAILS", "").split(",") if e.strip()
)

# ---- Pre-launch mode ----
# Public before launch: only the town lists and the waiting list, plus
# admin sign-in and the admin screens for them. Every other route answers
# 404 and only admin accounts can sign in. Turn off at launch.
PRELAUNCH_MODE = os.getenv("PRELAUNCH_MODE", "false").strip().lower() == "true"
