from fastapi import FastAPI
from app.routers import (
    orders,
    pharmacies,
    users,
    prescriptions,
    payments,
    admin_verifications,
    admin_pharmacies,
    admin_orders,
    admin_payments,
)
from app.payments import webhooks


app = FastAPI()

app.include_router(users.router)
app.include_router(orders.router)
app.include_router(pharmacies.router)
app.include_router(prescriptions.router)
app.include_router(payments.router)
app.include_router(admin_verifications.router)
app.include_router(admin_pharmacies.router)
app.include_router(admin_orders.router)
app.include_router(admin_payments.router)
app.include_router(webhooks.router)


@app.get("/")
def root():
    return {"message": "Project Aegis is running"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}
