"""Typed data contracts. Decimal prevents binary floating-point money errors."""
from datetime import date
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

Money = Decimal

class Line(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=160)
    quantity: Decimal = Field(gt=0, le=100000, max_digits=12, decimal_places=3)
    unit_price: Money = Field(ge=0, le=10000000, max_digits=14, decimal_places=4)
    line_total: Money = Field(ge=0, le=10000000, max_digits=14, decimal_places=2)

class Invoice(BaseModel):
    """Unknown fields remain null instead of being invented."""
    model_config = ConfigDict(extra="forbid")
    supplier: str | None = Field(default=None, max_length=160)
    invoice_number: str | None = Field(default=None, max_length=80)
    invoice_date: date | None = None
    po_number: str | None = Field(default=None, max_length=80)
    currency: Literal["GBP", "USD", "EUR"] | None = None
    subtotal: Money | None = Field(default=None, ge=0, le=10000000, max_digits=14, decimal_places=2)
    tax: Money | None = Field(default=None, ge=0, le=10000000, max_digits=14, decimal_places=2)
    total: Money | None = Field(default=None, ge=0, le=10000000, max_digits=14, decimal_places=2)
    lines: list[Line] = Field(default_factory=list, max_length=150)

class PurchaseLine(BaseModel):
    sku: str
    quantity: Decimal = Field(gt=0, le=100000)
    unit_price: Decimal = Field(ge=0, le=10000000)

class PurchaseOrder(BaseModel):
    po_number: str
    supplier: str
    currency: Literal["GBP", "USD", "EUR"]
    lines: list[PurchaseLine] = Field(min_length=1)

class ReceiptLine(BaseModel):
    sku: str
    received: Decimal = Field(gt=0, le=100000)

class Receipt(BaseModel):
    receipt_number: str
    po_number: str
    lines: list[ReceiptLine] = Field(min_length=1)

class Finding(BaseModel):
    code: str
    severity: Literal["block", "review", "info"]
    message: str

class ReviewRequest(BaseModel):
    decision: Literal["approve", "reject", "save"]
    reviewer: str = Field(min_length=2, max_length=80)
    note: str = Field(min_length=3, max_length=1000)
    version: int = Field(ge=1)
    invoice: Invoice | None = None
