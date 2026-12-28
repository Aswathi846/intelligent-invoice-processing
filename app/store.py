"""SQLite for local dev; PostgreSQL adapter for deployment.

Writes serialize through a transaction-scoped mutex. The queue uses atomic leases,
so workers can crash without losing the original job. No external broker required.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import sqlite3
import time
import uuid
from app.config import Settings
from app.schema import Invoice, PurchaseOrder, Receipt, ReviewRequest, Finding
from app.extraction import norm, matching_quote_words
from app.ocr import Word
from app.matching import validate, reconcile
from app.anomaly import score
from app.reference import ORDERS, RECEIPTS

def uid():
    return str(uuid.uuid4())

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")

def dumps(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),default=str)

class Conflict(ValueError): pass
class NotFound(KeyError): pass

class Store:
    def __init__(self, settings: Settings):
        self.settings=settings
        self.pg=bool(settings.database_url)

    def connect(self):
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row
            return psycopg.connect(self.settings.database_url,row_factory=dict_row,connect_timeout=5)
        conn=sqlite3.connect(self.settings.data_dir/"invoices.sqlite3",timeout=15)
        conn.row_factory=sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def q(self, conn, sql, params=()):
        return conn.execute(sql.replace("?", "%s") if self.pg else sql, params)

    @contextmanager
    def transaction(self, write=False, lock=True):
        conn=self.connect()
        try:
            if write and not self.pg:
                conn.execute("BEGIN IMMEDIATE")
            if write and self.pg and lock:
                self.q(conn,"SELECT id FROM write_mutex WHERE id=1 FOR UPDATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialise(self):
        with self.transaction(write=True,lock=False) as c:
            if self.pg:
                self.q(c,"SELECT pg_advisory_xact_lock(742103)")
            blob="BYTEA" if self.pg else "BLOB"
            for statement in [
                "CREATE TABLE IF NOT EXISTS write_mutex (id INTEGER PRIMARY KEY)",
                "INSERT INTO write_mutex(id) VALUES(1) ON CONFLICT(id) DO NOTHING",
                f"""CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, sha256 TEXT UNIQUE NOT NULL, filename TEXT NOT NULL,
                    payload {blob} NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                    lease_token TEXT, lease_until DOUBLE PRECISION, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
                    invoice_key TEXT, invoice_json TEXT, evidence_json TEXT, pages_json TEXT,
                    findings_json TEXT, anomaly_json TEXT, extraction_json TEXT, elapsed_ms DOUBLE PRECISION,
                    error TEXT, reviewer TEXT, decision_note TEXT)""",
                "CREATE INDEX IF NOT EXISTS idx_docs_state ON documents(state, created_at)",
                "CREATE INDEX IF NOT EXISTS idx_docs_key ON documents(invoice_key)",
                """CREATE TABLE IF NOT EXISTS audit_events (
                    id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                    created_at TEXT NOT NULL, event_type TEXT NOT NULL, actor TEXT NOT NULL,
                    details_json TEXT NOT NULL)""",
                "CREATE INDEX IF NOT EXISTS idx_audit_doc ON audit_events(document_id, created_at)",
                "CREATE TABLE IF NOT EXISTS purchase_orders (po_number TEXT PRIMARY KEY, data_json TEXT NOT NULL)",
                """CREATE TABLE IF NOT EXISTS receipts (
                    receipt_number TEXT PRIMARY KEY, po_number TEXT NOT NULL REFERENCES purchase_orders(po_number),
                    data_json TEXT NOT NULL)""",
            ]:
                self.q(c,statement)
            for po in ORDERS:
                self.q(c,"INSERT INTO purchase_orders VALUES (?,?) ON CONFLICT(po_number) DO NOTHING",(po.po_number,po.model_dump_json()))
            for rec in RECEIPTS:
                self.q(c,"INSERT INTO receipts VALUES (?,?,?) ON CONFLICT(receipt_number) DO NOTHING",(rec.receipt_number,rec.po_number,rec.model_dump_json()))

    def event(self,c,docid,kind,actor,details):
        self.q(c,"INSERT INTO audit_events VALUES (?,?,?,?,?,?)",(uid(),docid,stamp(),kind,actor,dumps(details)))

    def upload(self, name, blob):
        digest=hashlib.sha256(blob).hexdigest()
        with self.transaction(write=True) as c:
            existing=self.q(c,"SELECT id,state FROM documents WHERE sha256=?",(digest,)).fetchone()
            if existing:
                self.event(c,existing["id"],"duplicate_upload","system",{"sha256":digest})
                return {"id":existing["id"],"state":existing["state"],"duplicate":True}
            docid=uid()
            now=stamp()
            self.q(c,"INSERT INTO documents(id,sha256,filename,payload,state,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                   (docid,digest,name,blob,"queued",now,now))
            self.event(c,docid,"uploaded","system",{"filename":name,"bytes":len(blob)})
            return {"id":docid,"state":"queued","duplicate":False}

    def claim(self):
        now=time.time()
        with self.transaction(write=True) as c:
            expired=self.q(c,"SELECT id FROM documents WHERE state='processing' AND lease_until<? AND attempts>=?",(now,self.settings.max_attempts)).fetchall()
            for row in expired:
                self.q(c,"UPDATE documents SET state='failed',error='Processing lease expired',lease_token=NULL,lease_until=NULL,updated_at=?,version=version+1 WHERE id=?",(stamp(),row["id"]))
                self.event(c,row["id"],"failed","worker",{"reason":"lease expired"})
            row=self.q(c,"SELECT id,payload,attempts FROM documents WHERE (state='queued' OR (state='processing' AND lease_until<?)) AND attempts<? ORDER BY created_at LIMIT 1",(now,self.settings.max_attempts)).fetchone()
            if not row:
                return None
            token=uid()
            self.q(c,"UPDATE documents SET state='processing',attempts=attempts+1,lease_token=?,lease_until=?,updated_at=?,version=version+1 WHERE id=?",(token,now+self.settings.lease_seconds,stamp(),row["id"]))
            self.event(c,row["id"],"processing","worker",{"attempt":row["attempts"]+1})
            return {"id":row["id"],"payload":bytes(row["payload"]),"token":token,"attempt":row["attempts"]+1}

    @staticmethod
    def key(invoice):
        if invoice.supplier and invoice.invoice_number:
            a,b=norm(invoice.supplier),norm(invoice.invoice_number)
            if a and b:
                return a+":"+b
        return None

    def checks(self,c,docid,invoice,evidence):
        findings=validate(invoice,evidence)
        key=self.key(invoice)
        if key:
            duplicate=self.q(c,"SELECT id FROM documents WHERE invoice_key=? AND id<>? AND state NOT IN ('rejected','failed') LIMIT 1",(key,docid)).fetchone()
            if duplicate:
                findings.append(Finding(code="duplicate_invoice",severity="block",message="Another non-rejected invoice has the same supplier and number."))
        po_row=self.q(c,"SELECT data_json FROM purchase_orders WHERE po_number=?",(invoice.po_number or "",)).fetchone()
        po=PurchaseOrder.model_validate_json(po_row["data_json"]) if po_row else None
        recs=[Receipt.model_validate_json(r["data_json"]) for r in self.q(c,"SELECT data_json FROM receipts WHERE po_number=?",(invoice.po_number or "",)).fetchall()]
        billed={}
        for r in self.q(c,"SELECT invoice_json FROM documents WHERE state='approved' AND id<>?",(docid,)).fetchall():
            inv=Invoice.model_validate_json(r["invoice_json"])
            if inv.po_number == invoice.po_number:
                for line in inv.lines:
                    sku=line.sku.upper()
                    billed[sku]=billed.get(sku,Decimal(0))+line.quantity
        findings.extend(reconcile(invoice,po,recs,billed))
        anomaly, af=score(invoice)
        findings.extend(af)
        return findings,anomaly,key

    def complete(self,job,invoice,evidence,pages,extraction,elapsed_ms):
        with self.transaction(write=True) as c:
            active=self.q(c,"SELECT state,lease_token,lease_until FROM documents WHERE id=?",(job["id"],)).fetchone()
            if not active or active["state"]!="processing" or active["lease_token"]!=job["token"] or active["lease_until"]<time.time():
                return False  # stale workers cannot overwrite a newer attempt
            findings,anomaly,key=self.checks(c,job["id"],invoice,evidence)
            state="review" if any(f.severity in {"block","review"} for f in findings) else "ready"
            self.q(c,"""UPDATE documents SET state=?,invoice_key=?,invoice_json=?,evidence_json=?,pages_json=?,
                findings_json=?,anomaly_json=?,extraction_json=?,elapsed_ms=?,error=NULL,lease_token=NULL,
                lease_until=NULL,updated_at=?,version=version+1 WHERE id=?""",
                (state,key,invoice.model_dump_json(),dumps(evidence),dumps(pages),dumps([f.model_dump() for f in findings]),dumps(anomaly),dumps(extraction),elapsed_ms,stamp(),job["id"]))
            self.event(c,job["id"],"extracted","worker",{"state":state,"finding_codes":[f.code for f in findings],"elapsed_ms":elapsed_ms})
            return True

    def fail(self,job,message,permanent=False):
        with self.transaction(write=True) as c:
            row=self.q(c,"SELECT state,lease_token FROM documents WHERE id=?",(job["id"],)).fetchone()
            if not row or row["state"]!="processing" or row["lease_token"]!=job["token"]:
                return
            state="failed" if permanent or job["attempt"]>=self.settings.max_attempts else "queued"
            self.q(c,"UPDATE documents SET state=?,error=?,lease_token=NULL,lease_until=NULL,updated_at=?,version=version+1 WHERE id=?",
                   (state,message[:250],stamp(),job["id"]))
            self.event(c,job["id"],state,"worker",{"reason":message[:250]})

    def payload(self, docid):
        with self.transaction() as c:
            row = self.q(c, "SELECT payload FROM documents WHERE id=?", (docid,)).fetchone()
            if row is None:
                raise NotFound(docid)
            return bytes(row["payload"])

    def get(self,docid):
        with self.transaction() as c:
            row=self.q(c,"SELECT * FROM documents WHERE id=?",(docid,)).fetchone()
            if row is None:
                raise NotFound(docid)
            data=dict(row)
            data.pop("payload")
            data.pop("lease_token")
            data.pop("lease_until")
            for field in ("invoice","evidence","pages","findings","anomaly","extraction"):
                v=data.pop(field+"_json")
                data[field]=json.loads(v) if v is not None else None
            # Older persisted evidence used page-wide keyword matches. Recompute
            # the display geometry from the original stored word tokens, without
            # mutating historical findings, confidence values, or review decisions.
            pages = {p["number"]: p for p in (data["pages"] or [])}
            for evidence in (data["evidence"] or {}).values():
                page = pages.get(evidence.get("page"))
                words = [Word(**w) for w in page.get("words", [])] if page else []
                evidence["boxes"] = [w.box for w in matching_quote_words(
                    words, evidence.get("quote", ""))]
            data["audit"]=[{**dict(r),"details":json.loads(r["details_json"])} for r in self.q(c,"SELECT * FROM audit_events WHERE document_id=? ORDER BY created_at,id",(docid,)).fetchall()]
            for a in data["audit"]:
                a.pop("details_json")
            return data

    def list(self,limit=100):
        with self.transaction() as c:
            rows=self.q(c,"SELECT id,filename,state,invoice_json,findings_json,created_at,updated_at,elapsed_ms,version FROM documents ORDER BY created_at DESC LIMIT ?",(limit,)).fetchall()
            return [{**{k:r[k] for k in r.keys() if k not in {"invoice_json","findings_json"}},
                "invoice":json.loads(r["invoice_json"]) if r["invoice_json"] else None,
                "findings":json.loads(r["findings_json"]) if r["findings_json"] else []} for r in rows]

    def approved(self):
        with self.transaction() as c:
            return [{"id":r["id"],"invoice":json.loads(r["invoice_json"])} for r in
                self.q(c,"SELECT id,invoice_json FROM documents WHERE state='approved' ORDER BY created_at").fetchall()]

    def metrics(self):
        import statistics
        with self.transaction() as c:
            counts={r["state"]:r["count"] for r in self.q(c,"SELECT state,COUNT(*) AS count FROM documents GROUP BY state").fetchall()}
            rows=self.q(c,"SELECT elapsed_ms,invoice_json,state FROM documents WHERE elapsed_ms IS NOT NULL").fetchall()
        times=sorted(r["elapsed_ms"] for r in rows)
        p95=times[max(0,__import__("math").ceil(.95*len(times))-1)] if times else None
        return {"counts":counts,"total":sum(counts.values()),"processed":len(times),
                "p50_ms":round(statistics.median(times),2) if times else None,"p95_ms":round(p95,2) if p95 is not None else None}

    def review(self,docid,req: ReviewRequest):
        with self.transaction(write=True) as c:
            row=self.q(c,"SELECT * FROM documents WHERE id=?",(docid,)).fetchone()
            if not row:
                raise NotFound(docid)
            if row["version"]!=req.version:
                raise Conflict("Record changed. Reload it before reviewing.")
            if row["state"] not in {"ready","review"}:
                raise Conflict("Only extracted invoices can be reviewed.")
            original=Invoice.model_validate_json(row["invoice_json"])
            if req.decision=="reject":
                if req.invoice is not None:
                    raise Conflict("Reject the original record; save corrections before rejection.")
                self.q(c,"UPDATE documents SET state='rejected',reviewer=?,decision_note=?,version=version+1,updated_at=? WHERE id=?",
                       (req.reviewer,req.note,stamp(),docid))
                self.event(c,docid,"rejected",req.reviewer,{"note":req.note})
            else:
                invoice=req.invoice if req.invoice is not None else original
                ev=json.loads(row["evidence_json"] or "{}")
                corrections={}
                for k,old in original.model_dump(mode="json").items():
                    new=invoice.model_dump(mode="json")[k]
                    if new!=old:
                        corrections[k]={"before":old,"after":new}
                        ev.pop(k,None)  # old OCR evidence no longer proves a corrected field
                findings,anomaly,key=self.checks(c,docid,invoice,ev)
                blocking=any(f.severity=="block" for f in findings)
                if req.decision=="approve" and blocking:
                    raise Conflict("Blocking checks remain. Correct the invoice or reject it; no approval recorded.")
                state="approved" if req.decision=="approve" else ("review" if findings else "ready")
                self.q(c,"""UPDATE documents SET state=?,invoice_key=?,invoice_json=?,evidence_json=?,findings_json=?,
                    anomaly_json=?,reviewer=?,decision_note=?,version=version+1,updated_at=? WHERE id=?""",
                    (state,key,invoice.model_dump_json(),dumps(ev),dumps([f.model_dump() for f in findings]),dumps(anomaly),req.reviewer,req.note,stamp(),docid))
                self.event(c,docid,"approved" if state=="approved" else "corrected",req.reviewer,{"note":req.note,"changes":corrections,"finding_codes":[f.code for f in findings]})
        return self.get(docid)

    def references(self):
        with self.transaction() as c:
            return {"purchase_orders":[json.loads(r["data_json"]) for r in self.q(c,"SELECT data_json FROM purchase_orders ORDER BY po_number").fetchall()],
                    "receipts":[json.loads(r["data_json"]) for r in self.q(c,"SELECT data_json FROM receipts ORDER BY receipt_number").fetchall()]}

    def add_order(self,po: PurchaseOrder):
        if len(set(x.sku.upper() for x in po.lines))!=len(po.lines):
            raise Conflict("Duplicate SKUs on purchase order.")
        with self.transaction(write=True) as c:
            if self.q(c,"SELECT 1 AS v FROM purchase_orders WHERE po_number=?",(po.po_number,)).fetchone():
                raise Conflict("Purchase order already exists.")
            self.q(c,"INSERT INTO purchase_orders VALUES (?,?)",(po.po_number,po.model_dump_json()))
        return po

    def add_receipt(self,rec: Receipt):
        with self.transaction(write=True) as c:
            if not self.q(c,"SELECT 1 AS v FROM purchase_orders WHERE po_number=?",(rec.po_number,)).fetchone():
                raise Conflict("Unknown purchase order.")
            if self.q(c,"SELECT 1 AS v FROM receipts WHERE receipt_number=?",(rec.receipt_number,)).fetchone():
                raise Conflict("Receipt already exists.")
            self.q(c,"INSERT INTO receipts VALUES (?,?,?)",(rec.receipt_number,rec.po_number,rec.model_dump_json()))
        return rec
