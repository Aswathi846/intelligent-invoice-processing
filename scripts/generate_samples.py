"""Generate the fully fictional invoice fixture set and its ground truth."""
from pathlib import Path
import json
from decimal import Decimal
from datetime import date
import fitz

ROOT=Path(__file__).resolve().parents[1]
D=Decimal
def case(file,supplier,number,po,lines,expected,*,tax_rate="0.20",change_total="0.00",scanned=False,omit=(),note=None):
    subtotal=sum(D(q)*D(p) for _,_,q,p in lines)
    tax=(subtotal*D(tax_rate)).quantize(D(".01"))
    total=subtotal+tax+D(change_total)
    values={
        "supplier":supplier,"invoice_number":number,"invoice_date":"2026-12-15","po_number":po,
        "currency":"GBP","subtotal":f"{subtotal:.2f}","tax":f"{tax:.2f}","total":f"{total:.2f}",
        "lines":[{"sku":sku,"description":desc,"quantity":q,"unit_price":p,"line_total":f"{D(q)*D(p):.2f}"} for sku,desc,q,p in lines]
    }
    labels=[("supplier","Supplier"),("invoice_number","Invoice number"),("invoice_date","Invoice date"),("po_number","PO number"),("currency","Currency")]
    tail=[("subtotal","Subtotal"),("tax","VAT"),("total","Total due")]
    doc=fitz.open()
    page=doc.new_page(width=595,height=842)
    page.draw_rect(fitz.Rect(0,0,595,84),color=None,fill=(.08,.18,.26))
    page.insert_text((40,50),"INVOICE",fontsize=24,fontname="hebo",color=(1,1,1))
    page.insert_text((40,108),"Synthetic portfolio fixture - not payable",fontsize=11,color=(.3,.4,.45))
    y=145
    for k,label in labels:
        if k not in omit:
            page.insert_text((40,y),f"{label}: {values[k]}",fontsize=14)
            y+=26
    y+=18
    page.draw_line((40,y-12),(550,y-12),color=(.6,.65,.7),width=1)
    page.insert_text((40,y+6),"SKU   Description   Qty   Unit price   Amount",fontsize=12,fontname="hebo")
    y+=34
    for sku,desc,q,p in lines:
        page.insert_text((40,y),f"{sku}  {desc}  {q}  {D(p):.2f}  {D(q)*D(p):.2f}",fontsize=13)
        y+=25
    y+=25
    for k,label in tail:
        if k not in omit:
            page.insert_text((40,y),f"{label}: {values[k]}",fontsize=14,fontname="hebo" if k=="total" else "helv")
            y+=28
    if note:
        page.insert_text((40,y+28),note,fontsize=10)
    dest=ROOT/"samples"/file
    if scanned:
        pix=page.get_pixmap(matrix=fitz.Matrix(2.2,2.2))
        if file.endswith(".png"):
            pix.save(dest)
        else:
            image_pdf=fitz.open()
            p=image_pdf.new_page(width=595,height=842)
            p.insert_image(p.rect,stream=pix.tobytes("png"))
            image_pdf.save(dest, deflate=True)
            image_pdf.close()
    else:
        doc.save(dest)
    doc.close()
    for k in omit:
        values[k]=None
    return {"file":file,"expected_state":expected,"ground_truth":values}

def generate():
    (ROOT/"samples").mkdir(exist_ok=True)
    rows=[
        case("01-valid.pdf","Northstar Office Supplies","INV-1001","PO-1001",[("PAPER-A4","Copy paper","10","4.50"),("INK-BLK","Black ink","2","22.50")],"ready"),
        case("02-scanned.png","Northstar Office Supplies","INV-1002","PO-1001",[("PAPER-A4","Copy paper","4","4.50"),("INK-BLK","Black ink","1","22.50")],"ready",scanned=True),
        case("03-over-received.pdf","Harbour Tech Ltd","INV-2001","PO-1002",[("USB-C","USB cable","28","8.00"),("DOCK-01","Dock station","1","65.00")],"review"),
        case("04-total-error.pdf","Oakfield Services","INV-3001","PO-1003",[("DESK-01","Office desk","1","150.00")],"review",change_total="7.00"),
        case("05-missing-po.pdf","Harbour Tech Ltd","INV-2002","PO-1002",[("USB-C","USB cable","2","8.00")],"review",omit=("po_number",)),
        case("06-duplicate-number.pdf","Northstar Office Supplies","INV-1001","PO-1001",[("PAPER-A4","Copy paper","10","4.50"),("INK-BLK","Black ink","2","22.50")],"review",note="Copy of invoice for demonstration."),
        case("07-scan-pdf.pdf","Oakfield Services","INV-3002","PO-1003",[("DESK-01","Office desk","1","150.00")],"review",scanned=True),
        case("08-outlier.pdf","Harbour Tech Ltd","INV-2003","PO-1002",[("USB-C","USB cable","100","900.00")],"review"),
    ]
    (ROOT/"samples"/"manifest.json").write_text(json.dumps(rows,indent=2)+"\n")
    return rows
if __name__=="__main__":
    print(f"Generated {len(generate())} synthetic invoices.")
