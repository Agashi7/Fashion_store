from pydantic import BaseModel


class CreatePaymentOrderIn(BaseModel):
    order_id: str


class CreatePaymentOrderOut(BaseModel):
    razorpay_order_id: str
    razorpay_key_id: str
    amount_paise: int
    currency: str
