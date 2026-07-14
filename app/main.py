from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()

@app.get("/")
def root():
    return {"message": "Project Aegis is running"}

@app.get("/pharmacies")
def pharmacies():
    return [
        {
            "id": 1,
            "name": "Ezim Pharmacy",
            "city": "Makurdi",
        },
        {
            "id": 2,
            "name": "Sunny Gold Pharmacy",
            "city": "Otukpo",
        },
        {
            "id": 3,
            "name": "Okeyson Pharmacy",
            "city": "Adoka",
        }
    ]

@app.get("/pharmacies/{pharmacy_id}")
def pharmacy(pharmacy_id: int):
    pharmacies = {
        1: {
            "id": 1,
            "name": "Ezim Pharmacy",
            "city": "Makurdi"
        },
        2: {
            "id": 2,
            "name": "Sunny Gold Pharmacy",
            "city": "Otukpo"
        },
        3: {
            "id": 3,
            "name": "Okeyson Pharmacy",
            "city": "Adoka"
        }
    }
    return pharmacies.get(pharmacy_id, {"error": "Pharmacy not found"})

class MedicineOrder(BaseModel):
    medicine_name: str
    quantity: int


@app.post("/orders")
def create_order(order: MedicineOrder):
    return {
        "message": "Order received",
        "order": order
    }