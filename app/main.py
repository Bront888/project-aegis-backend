from fastapi import FastAPI
from app.routers import orders, pharmacies, users



app = FastAPI()

app.include_router(users.router)
app.include_router(orders.router)
app.include_router(pharmacies.router)


@app.get("/")
def root():
    return {"message": "Project Aegis is running"}

@app.get("/health")
def health_check():
    return {"status": "healthy"}

#just don't want to let today go by too
