from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import CORS_ALLOW_ORIGINS

from app.payments import webhooks
from app.routers.admin_orders import router as admin_orders_router
from app.routers.admin_audit import router as admin_audit_router
from app.routers.admin_contracts import router as admin_contracts_router
from app.routers.contracts import router as contracts_router
from app.routers.coverage import router as coverage_router
from app.routers.locations import router as locations_router
from app.routers.payouts import router as payouts_router
from app.routers.courier_balance import router as courier_balance_router
from app.routers.courier_jobs import router as courier_jobs_router
from app.routers.opening import router as opening_router
from app.routers.app_info import router as app_info_router
from app.routers.waitlist import router as waitlist_router
from app.routers.pharmacist_medicines import router as pharmacist_medicines_router
from app.routers.admin_dispatch import router as admin_dispatch_router
from app.routers.admin_payouts import router as admin_payouts_router
from app.routers.admin_locations import router as admin_locations_router
from app.routers.admin_2fa import router as admin_2fa_router
from app.routers.admin_payments import router as admin_payments_router
from app.routers.admin_pharmacies import router as admin_pharmacies_router
from app.routers.admin_verifications import router as admin_verifications_router
from app.routers.auth import router as auth_router
from app.routers.admin_medicines import router as admin_medicines_router
from app.routers.care import router as care_router
from app.routers.courier_finance import router as courier_finance_router
from app.routers.catalog import router as catalog_router
from app.routers.inventory import router as inventory_router
from app.routers.orders import router as orders_router
from app.routers.payments import router as payments_router
from app.routers.pharmacies import router as pharmacies_router
from app.routers.prescriptions import router as prescriptions_router
from app.routers.stats import router as stats_router
from app.routers.uploads import router as uploads_router
from app.routers.users import router as users_router

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)
# The nearest-town query string holds the visitor's coordinates: keep it out
# of the access log.
import logging as _logging  # noqa: E402


class _RedactLocationQuery(_logging.Filter):
    def filter(self, record):
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) \
                and args[2].startswith("/locations/nearest-town"):
            record.args = (*args[:2], "/locations/nearest-town?[redacted]", *args[3:])
        return True


_logging.getLogger("uvicorn.access").addFilter(_RedactLocationQuery())

# Added last, so it runs first: closed routes never reach CORS or the app.
from app.prelaunch import PrelaunchGate  # noqa: E402
app.add_middleware(PrelaunchGate)

app.include_router(users_router)
app.include_router(auth_router)
app.include_router(uploads_router)
app.include_router(stats_router)
app.include_router(catalog_router)
app.include_router(inventory_router)
app.include_router(admin_medicines_router)
app.include_router(orders_router)
app.include_router(pharmacies_router)
app.include_router(prescriptions_router)
app.include_router(payments_router)
app.include_router(care_router)
app.include_router(courier_finance_router)
app.include_router(admin_verifications_router)
app.include_router(admin_pharmacies_router)
app.include_router(admin_orders_router)
app.include_router(admin_audit_router)
app.include_router(admin_contracts_router)
app.include_router(contracts_router)
app.include_router(coverage_router)
app.include_router(locations_router)
app.include_router(payouts_router)
app.include_router(courier_balance_router)
app.include_router(courier_jobs_router)
app.include_router(opening_router)
app.include_router(admin_dispatch_router)
app.include_router(admin_payouts_router)
app.include_router(admin_locations_router)
app.include_router(admin_2fa_router)
app.include_router(admin_payments_router)
app.include_router(webhooks.router)
app.include_router(app_info_router)
app.include_router(waitlist_router)
app.include_router(pharmacist_medicines_router)


@app.get("/")
def root():
    return {"message": "Project Aegis is running"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}



# Every 429 tells the client when to try again.
from fastapi.exception_handlers import http_exception_handler as _default_http_handler  # noqa: E402
from starlette.exceptions import HTTPException as _StarletteHTTPException  # noqa: E402


@app.exception_handler(_StarletteHTTPException)
async def _retry_after_on_429(request, exc):
    if exc.status_code == 429:
        headers = dict(exc.headers or {})
        headers.setdefault("Retry-After", "60")
        exc.headers = headers
    return await _default_http_handler(request, exc)
