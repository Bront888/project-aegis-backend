from pydantic import BaseModel, ConfigDict

class MedicineOrder(BaseModel):
    medicine_name: str
    quantity: int


class OrderResponse(BaseModel):
    id: int
    medicine_name: str
    quantity: int

    model_config = ConfigDict(from_attributes=True)


class MessageResponse(BaseModel):
    message: str


class UserCreate(BaseModel):
    full_name: str
    email: str
    phone_number: str
    password: str
    role: str  # e.g., 'patient', 'pharmacist', 'courier', 'admin'