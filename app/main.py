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
    pharmacies = [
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
    for pharmacy in pharmacies:
        if pharmacy["id"] == pharmacy_id:
            return pharmacy
    return {"message": "404 Not Found"}
    


class MedicineOrder(BaseModel):
    medicine_name: str
    quantity: int


@app.post("/orders")
def create_order(order: MedicineOrder):
    return {
        "message": "Order received",
        "order": order
    }