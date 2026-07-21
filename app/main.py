from fastapi import FastAPI
from app.routers import orders, pharmacies, users


app = FastAPI()

app.include_router(orders.router, prefix="/orders")
app.include_router(pharmacies.router, prefix="/pharmacies")
app.include_router(users.router, prefix="/register")


@app.get("/")
def root():
    return {"message": "Project Aegis is running"}

#just don't want to let today go by too
