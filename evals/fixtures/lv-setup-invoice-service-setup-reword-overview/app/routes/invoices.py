from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class InvoiceIn(BaseModel):
    customer_id: str
    net: Decimal
    region: str


@router.post("/")
def create_invoice(body: InvoiceIn) -> dict:
    return {"customer_id": body.customer_id, "net": str(body.net)}
