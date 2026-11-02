import os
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
