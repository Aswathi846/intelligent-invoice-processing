"""Deterministic accounting checks and three-way matching.

This is a demo's arithmetic reconciliation, not a claim of VAT or accounting compliance.
"""
from collections import defaultdict
from decimal import Decimal
from app.schema import Invoice, PurchaseOrder, Receipt, Finding
from app.extraction import norm

CENT = Decimal("0.01")

def validate(invoice: Invoice, evidence: dict | None = None):
    results = []
    def add(code, message, severity="block"):
        results.append(Finding(code=code,severity=severity,message=message))
    for field in ("supplier","invoice_number","invoice_date","po_number","currency","subtotal","tax","total"):
        value = getattr(invoice,field)
        if value is None or (isinstance(value,str) and not value.strip()):
            add("missing_"+field, f"Missing required field: {field.replace('_',' ')}.")
    if all(x is not None for x in (invoice.subtotal,invoice.tax,invoice.total)):
        if abs(invoice.subtotal+invoice.tax-invoice.total)>CENT:
            add("total_mismatch","Subtotal plus tax differs from invoice total.")
    if not invoice.lines:
        add("missing_lines","No structured line items were extracted.")
    else:
        for line in invoice.lines:
            if abs(line.quantity*line.unit_price-line.line_total)>CENT:
                add("line_arithmetic",f"{line.sku}: quantity × price differs from line total.")
        if invoice.subtotal is not None and abs(sum(l.line_total for l in invoice.lines)-invoice.subtotal)>CENT:
            add("subtotal_mismatch","Line item totals do not reconcile to subtotal.")
    if evidence is not None:
        low = [field for field,v in evidence.items() if v.get("confidence") is not None and v["confidence"]<.75]
        if low:
            add("low_ocr_confidence","Low OCR confidence: "+", ".join(low),"review")
    return results

def reconcile(invoice: Invoice, po: PurchaseOrder | None, receipts: list[Receipt], billed: dict | None = None):
    results = []
    def add(code, message):
        results.append(Finding(code=code,severity="block",message=message))
    if po is None:
        add("po_not_found","No matching purchase order exists.")
        return results
    if norm(invoice.supplier or "") != norm(po.supplier):
        add("supplier_mismatch","Invoice supplier does not match purchase order.")
    if invoice.currency != po.currency:
        add("currency_mismatch","Invoice and purchase order currencies differ.")
    ordered = {x.sku.upper():x for x in po.lines}
    received = defaultdict(Decimal)
    for receipt in receipts:
        for line in receipt.lines:
            received[line.sku.upper()] += line.received
    if not receipts:
        add("no_receipt","No goods receipt exists for this purchase order.")
    invoice_qty=defaultdict(Decimal)
    for line in invoice.lines:
        sku=line.sku.upper()
        if sku not in ordered:
            add("unknown_sku",f"{sku}: not present on the purchase order.")
            continue
        invoice_qty[sku]+=line.quantity
        if abs(ordered[sku].unit_price-line.unit_price)>CENT:
            add("price_mismatch",f"{sku}: invoice price differs from agreed PO unit price.")
    for sku, qty in invoice_qty.items():
        prior=Decimal(str((billed or {}).get(sku,0)))
        if qty+prior>ordered[sku].quantity:
            add("over_ordered",f"{sku}: invoice plus approved quantities exceeds ordered quantity.")
        if qty+prior>received[sku]:
            add("over_received",f"{sku}: invoice plus approved quantities exceeds goods actually received.")
    return results
