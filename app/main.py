from fastapi import FastAPI, HTTPException
from app.database import SessionLocal
from app.models import Order
from pydantic import BaseModel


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
            return pharmacy_profiles
    raise HTTPException(
        status_code = 404,
        detail = "Pharmacy not found"
        )


class MedicineOrder(BaseModel):
    medicine_name: str
    quantity: int


@app.post("/orders")
def create_order(order: MedicineOrder):
    db = SessionLocal()
    
    db_order = Order(
        medicine_name=order.medicine_name,
        quantity=order.quantity
    )

    
    # Here you would typically add the order to the database
    db.add(db_order)
    db.commit()
    db.refresh(db_order)

    db.close()
    
    return {
        "message": "Order received",
        "order": db_order
    }


@app.get("/orders/")
def get_orders():
    db = SessionLocal()
    orders = db.query(Order).all()

    db.close()

    return orders

@app.get("/orders/{order_id}")
def get_order(order_id: int):
    db = SessionLocal()
    order = db.query(Order).filter(Order.id == order_id).first()

    if order is None:
        db.close()
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )
    db.close()
    return order
    

@app.get("/search")
def search_pharmacies(city: str):
    results = []
    for pharmacy in pharmacy_profiles:
        if pharmacy["city"].lower() == city.lower():
            results.append(pharmacy)
    return results


@app.put("/orders/{order_id}")
def update_order(order_id: int, order: MedicineOrder):
    db = SessionLocal()
    order_to_update = db.query(Order).filter(Order.id == order_id).first()

    if order_to_update is None:
        db.close()
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )
    
    order_to_update.medicine_name = order.medicine_name
    order_to_update.quantity = order.quantity
    db.commit()
    db.refresh(order_to_update)
    db.close()
    return order_to_update