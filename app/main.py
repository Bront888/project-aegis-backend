from fastapi import FastAPI
from app.routers import orders, pharmacies, users, prescriptions



app = FastAPI()

app.include_router(users.router)
app.include_router(orders.router)
app.include_router(pharmacies.router)
app.include_router(prescriptions.router)


@app.get("/")
def root():
    return {"message": "Project Aegis is running"}

@app.get("/health")
def health_check():
    return {"status": "healthy"}
