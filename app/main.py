from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from app import database


app = FastAPI()


@app.get("/")
def root():
    return {"message": "Project Aegis is running"}


#Pharmacy lists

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
        },
        {
            "id": 4,
            "name": "Gonna's Pharmarcy",
            "city": "Otukpo"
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
    raise HTTPException(
        status_code = 404,
        detail = "Pharmacy not found"
        )


class MedicineOrder(BaseModel):
    medicine_name: str
    quantity: int


@app.post("/orders")
def create_order(order: MedicineOrder):
    return {
        "message": "Order received",
        "order": order
    }

class UserProfile(BaseModel):
    name: str
    age: int
    gender: str
    city: str
    phone_number: int


@app.post("/patient-profile")
def create_patient_profile(user_profile: UserProfile):
    return {
        "message": "Patient profile created",
        "patient": user_profile
    }


@app.get("/search")
def search_pharmacies(city: str):
    results = []
    for pharmacy in pharmacy_profiles:
        if pharmacy["city"].lower() == city.lower():
            results.append(pharmacy)
    return results