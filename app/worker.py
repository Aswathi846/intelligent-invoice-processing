"""Standalone worker; can be restarted independently from HTTP API."""
import logging
import time
from app.config import Settings
from app.store import Store
from app.ocr import extract_pages, DocumentError
from app.extraction import extract_invoice

log=logging.getLogger(__name__)

def run_one(store: Store):
    job=store.claim()
    if not job:
        return False
    start=time.perf_counter()
    try:
        pages=extract_pages(job["payload"],store.settings.max_pages)
        inv,ev,meta=extract_invoice(pages,store.settings)
        store.complete(job,inv,ev,[p.json() for p in pages],meta,round((time.perf_counter()-start)*1000,2))
    except DocumentError as exc:
        store.fail(job,str(exc),permanent=True)
    except Exception as exc:
        # Never log invoices or credentials. Retry boundedly; document corruption fails permanently.
        log.warning("job %s failed (%s)",job["id"],type(exc).__name__)
        store.fail(job,f"Processing error: {type(exc).__name__}")
    return True

def main():
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    store=Store(Settings())
    store.initialise()
    log.info("Invoice worker started")
    while True:
        if not run_one(store):
            time.sleep(store.settings.poll_seconds)

if __name__=="__main__":
    main()
