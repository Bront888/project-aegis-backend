from fastapi import FastAPI
from app.routers import care, orders, pharmacies, users, prescriptions, payments
from app.payments import webhooks


app = FastAPI()

app.include_router(users.router)
app.include_router(orders.router)
app.include_router(pharmacies.router)
app.include_router(prescriptions.router)
app.include_router(payments.router)
app.include_router(care.router)
app.include_router(webhooks.router)


@app.get("/")
def root():
    return {"message": "Project Aegis is running"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}
