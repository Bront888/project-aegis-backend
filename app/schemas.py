from pydantic import BaseModel

class MedicineOrder(BaseModel):
    medicine_name: str
    quantity: int