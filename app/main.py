from fastapi import FastAPI
from app.routers import orders
from app.routers import pharmacies


app = FastAPI()

app.include_router(orders.router, prefix="/orders")
app.include_router(pharmacies.router, prefix="/pharmacies")


@app.get("/")
def root():
    return {"message": "Project Aegis is running"}
