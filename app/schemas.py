from pydantic import BaseModel, ConfigDict

class UserCreate(BaseModel):
    full_name: str
    email: str
    phone_number: str
    password: str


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
    pharmacy_id: int


class OrderResponse(BaseModel):
    id: int
    medicine_name: str
    quantity: int
    status: str

    model_config = ConfigDict(from_attributes=True)


class OrderTransition(BaseModel):
    status: str


class MessageResponse(BaseModel):
    message: str


class PharmacyCreate(BaseModel):
    name: str
    city: str


class PharmacyResponse(BaseModel):
    id: int
    name: str
    city: str

    model_config = ConfigDict(from_attributes=True)
