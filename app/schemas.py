from pydantic import BaseModel, ConfigDict

class UserCreate(BaseModel):
    full_name: str
    email: str
    phone_number: str
    password: str
    role: str  # e.g., 'patient', 'pharmacist', 'courier', 'admin'


class UserLogin(BaseModel):
    email: str
    password: str


class UserResponse(BaseModel):
    id: int
    full_name: str
    email: str
    phone_number: str
    role: str

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str


class LoginResponse(UserResponse):
    access_token: str
    token_type: str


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