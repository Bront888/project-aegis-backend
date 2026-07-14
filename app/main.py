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
            "name": "Ezim Pharmacy",
            "city": "Makurdi",
        },
        {
            "name": "Sunny Gold Pharmacy",
            "city": "Otukpo",
        },
        {
            "name": "Okeyson Pharmacy",
            "city": "Adoka",
        }
    ]