from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()

@app.get("/")
def root():
    return {"message": "Project Aegis is running"}


pharmacy_profiles = [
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
    for pharmacy in pharmacy_profiles:
        if pharmacy["id"] == pharmacy_id:
            return pharmacy
    return {"message": "Pharmacy not found"}
    


class MedicineOrder(BaseModel):
    medicine_name: str
    quantity: int


@app.post("/orders")
def create_order(order: MedicineOrder):
    return {
        "message": "Order received",
        "order": order
    }


@app.get("/search")
def search_pharmacies(city: str):
    results = [pharmacy for pharmacy in pharmacy_profiles if pharmacy["city"].lower() == city.lower()]
    return results