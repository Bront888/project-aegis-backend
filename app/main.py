from fastapi import FastAPI
from app.routers import care, orders, pharmacies, users, prescriptions, payments
from app.payments import webhooks


def create_app() -> FastAPI:
    from app.payments import webhooks
    from app.routers.admin_orders import router as admin_orders_router
    from app.routers.admin_payments import router as admin_payments_router
    from app.routers.admin_pharmacies import router as admin_pharmacies_router
    from app.routers.admin_verifications import router as admin_verifications_router
    from app.routers.orders import router as orders_router
    from app.routers.payments import router as payments_router
    from app.routers.pharmacies import router as pharmacies_router
    from app.routers.prescriptions import router as prescriptions_router
    from app.routers.users import router as users_router

app.include_router(users.router)
app.include_router(orders.router)
app.include_router(pharmacies.router)
app.include_router(prescriptions.router)
app.include_router(payments.router)
app.include_router(care.router)
app.include_router(webhooks.router)

    app.include_router(users_router)
    app.include_router(orders_router)
    app.include_router(pharmacies_router)
    app.include_router(prescriptions_router)
    app.include_router(payments_router)
    app.include_router(admin_verifications_router)
    app.include_router(admin_pharmacies_router)
    app.include_router(admin_orders_router)
    app.include_router(admin_payments_router)
    app.include_router(webhooks.router)

    @app.get("/")
    def root():
        return {"message": "Project Aegis is running"}

    @app.get("/health")
    def health_check():
        return {"status": "healthy"}

    return app


app = create_app()
