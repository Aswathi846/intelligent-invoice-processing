"""Fictional supplier and order data for demos; no genuine payment or personal data."""
from app.schema import PurchaseOrder, Receipt

ORDERS = [
    PurchaseOrder(po_number="PO-1001",supplier="Northstar Office Supplies",currency="GBP",
                  lines=[{"sku":"PAPER-A4","quantity":"20","unit_price":"4.50"},{"sku":"INK-BLK","quantity":"4","unit_price":"22.50"}]),
    PurchaseOrder(po_number="PO-1002",supplier="Harbour Tech Ltd",currency="GBP",
                  lines=[{"sku":"USB-C","quantity":"30","unit_price":"8.00"},{"sku":"DOCK-01","quantity":"5","unit_price":"65.00"}]),
    PurchaseOrder(po_number="PO-1003",supplier="Oakfield Services",currency="GBP",
                  lines=[{"sku":"DESK-01","quantity":"2","unit_price":"150.00"}]),
]
RECEIPTS = [
    Receipt(receipt_number="GR-2001",po_number="PO-1001",lines=[{"sku":"PAPER-A4","received":"20"},{"sku":"INK-BLK","received":"4"}]),
    Receipt(receipt_number="GR-2002",po_number="PO-1002",lines=[{"sku":"USB-C","received":"24"},{"sku":"DOCK-01","received":"5"}]),
    Receipt(receipt_number="GR-2003",po_number="PO-1003",lines=[{"sku":"DESK-01","received":"2"}]),
]
