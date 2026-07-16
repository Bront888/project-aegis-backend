from fastapi import APIRouter, HTTPException


router = APIRouter()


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


@router.get("/pharmacies")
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


@router.get("/pharmacies/{pharmacy_id}")
def pharmacy(pharmacy_id: int):
    for pharmacy in pharmacy_profiles:
        if pharmacy["id"] == pharmacy_id:
            return pharmacy
    raise HTTPException(
        status_code = 404,
        detail = "Pharmacy not found"
        )


@router.get("/search")
def search_pharmacies(city: str):
    results = []
    for pharmacy in pharmacy_profiles:
        if pharmacy["city"].lower() == city.lower():
            results.append(pharmacy)
    return results
