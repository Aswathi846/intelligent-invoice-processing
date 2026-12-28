"""HTTP API and same-origin dashboard; all API routes require a configured token."""
from contextlib import asynccontextmanager
from pathlib import Path
import json
import csv
import io
import secrets
from fastapi import FastAPI, UploadFile, File, HTTPException, Header, Depends, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from app.config import Settings
from app.store import Store, Conflict, NotFound
from app.ocr import detect_type, DocumentError
from app.preview import render_preview
from app.schema import ReviewRequest, PurchaseOrder, Receipt

STATIC=Path(__file__).parent/"static"

def create_app(settings: Settings | None=None):
    settings=settings or Settings()
    store=Store(settings)
    @asynccontextmanager
    async def lifespan(app):
        store.initialise()
        yield
    api=FastAPI(title="Invoice Intelligence API",version="1.0.0",lifespan=lifespan)
    api.state.store=store
    def auth(authorization: str | None=Header(default=None)):
        if settings.api_token and not secrets.compare_digest(authorization or "","Bearer "+settings.api_token):
            raise HTTPException(401,"Valid API bearer token required.")
    protected=[Depends(auth)]

    @api.exception_handler(Conflict)
    async def conflict(_,exc):
        return JSONResponse(status_code=409,content={"detail":str(exc)})
    @api.exception_handler(NotFound)
    async def missing(_,exc):
        return JSONResponse(status_code=404,content={"detail":"Document not found"})
    @api.get("/health")
    def health():
        return {"status":"ok"}  # liveness, not dependency readiness
    @api.get("/api/metrics",dependencies=protected)
    def metrics():
        return store.metrics()
    @api.post("/api/documents",status_code=202,dependencies=protected)
    async def upload(file: UploadFile=File(...)):
        try:
            blob=await file.read(settings.max_bytes+1)
            if len(blob)>settings.max_bytes:
                raise HTTPException(413,"Maximum upload size is 12 MiB.")
            try:
                detect_type(blob)
            except DocumentError as e:
                raise HTTPException(400,str(e)) from e
            name=Path((file.filename or "invoice").replace("\\","/")).name[:160]
            return await run_in_threadpool(store.upload,name,blob)
        finally:
            await file.close()
    @api.get("/api/documents",dependencies=protected)
    def documents(limit: int=Query(100,ge=1,le=500)):
        return store.list(limit)
    @api.get("/api/documents/{docid}",dependencies=protected)
    def document(docid: str):
        return store.get(docid)
    @api.get("/api/documents/{docid}/preview", dependencies=protected,
             responses={200: {"content": {"image/png": {}}}})
    def preview(docid: str, page: int = Query(1, ge=1, le=settings.max_pages)):
        try:
            image, count, overlay = render_preview(store.payload(docid), page, settings.max_pages)
        except DocumentError as exc:
            raise HTTPException(422, str(exc)) from exc
        return Response(image, media_type="image/png", headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "X-Page-Count": str(count), "X-Evidence-Overlay": "1" if overlay else "0",
        })
    @api.post("/api/documents/{docid}/review",dependencies=protected)
    def review(docid:str, req:ReviewRequest):
        return store.review(docid,req)
    @api.get("/api/reference",dependencies=protected)
    def reference():
        return store.references()
    @api.post("/api/reference/orders",status_code=201,dependencies=protected)
    def create_order(po:PurchaseOrder):
        return store.add_order(po)
    @api.post("/api/reference/receipts",status_code=201,dependencies=protected)
    def create_receipt(receipt:Receipt):
        return store.add_receipt(receipt)
    @api.get("/api/samples",dependencies=protected)
    def samples():
        root=STATIC.parent.parent/"samples"
        return json.loads((root/"manifest.json").read_text()) if (root/"manifest.json").exists() else []
    @api.post("/api/samples/{name}",status_code=202,dependencies=protected)
    def sample(name:str):
        root=STATIC.parent.parent/"samples"
        manifest=json.loads((root/"manifest.json").read_text())
        if name not in {r["file"] for r in manifest}:
            raise HTTPException(404,"Synthetic sample not found.")
        path=root/name
        return store.upload(name,path.read_bytes())
    @api.get("/api/export",dependencies=protected)
    def export():
        output=io.StringIO()
        writer=csv.writer(output)
        writer.writerow(["document_id","invoice_number","supplier","currency","subtotal","tax","total","po_number"])
        def safe(value):
            text=str(value or "")
            return "'"+text if text.lstrip().startswith(("=","+","-","@","\t","\r")) else text
        for row in store.approved():
            invoice=row["invoice"]
            writer.writerow([row["id"],*[safe(invoice[k]) for k in ("invoice_number","supplier","currency","subtotal","tax","total","po_number")]])
        return StreamingResponse(iter([output.getvalue()]),media_type="text/csv",
            headers={"Content-Disposition":"attachment; filename=approved-invoices.csv"})
    @api.get("/",include_in_schema=False)
    def root():
        return FileResponse(STATIC/"index.html")
    api.mount("/static",StaticFiles(directory=STATIC),name="static")
    return api

app=create_app()
