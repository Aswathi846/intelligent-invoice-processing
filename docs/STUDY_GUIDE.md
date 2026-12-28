# LedgerLens — Technical study guide

## 1. Understand the problem
Accounts payable teams receive invoices as PDFs or scans. They need to identify the supplier and invoice number, extract amounts and line items, check whether the goods were ordered and received, catch duplicate invoices, and record approval. A classifier or OCR-only notebook cannot solve this entire problem. LedgerLens joins document intelligence, ML, deterministic financial controls, backend engineering and a review interface.

**Example:** a supplier invoices 12 units, but the purchase order authorises 12 and the warehouse has received only 8. Even perfect OCR must never allow the unreceived 4 units to pass unflagged.

## 2. Set up the project yourself
1. Read README.md and install the prerequisites.
2. Create the virtual environment; install requirements.
3. Run `python -m app.dev` and open the dashboard.
4. Load the eight synthetic invoices, then inspect each status. Find a document's JSON using the API documentation at /docs.
5. Read code in the order below. For each stage, run a test and change a synthetic example, not a real invoice.
6. Run `python -m unittest discover -s tests -v` and `python -m scripts.evaluate --gate`. Compare output with the recorded benchmark.

### A request's journey

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant S as SQL Store
    participant W as Worker
    B->>A: Upload file
    A->>S: Store bytes and queue job
    A-->>B: HTTP 202 + document ID
    W->>S: Claim job with lease
    W->>W: Extract pages + fields
    W->>S: Reconcile and commit result
    B->>A: Poll document
    A-->>B: State, evidence, findings
    B->>A: Review with version and reason
    A->>S: Re-check controls + audit
    A-->>B: Updated decision
```

## 3. Document ingestion: app/ocr.py
- Validate contents using file signatures rather than trusting a filename.
- Apply upload, page and image limits. Reject unsupported or malformed files.
- For a PDF, PyMuPDF reads native text and word boxes for each page. A text-rich page is handled directly, avoiding OCR runtime and recognition error.
- When a page lacks enough native text, render it and call Tesseract English OCR. Images use OCR directly. OCR returns words, positions and recognition scores. The worker retains page source and evidence.
- Bounding boxes describe approximate positions on the processed page; the token matching in this demo is not a full layout-aware model.

Study task: compare page_sources for 01-valid.pdf, 02-scanned.png and 07-scan-pdf.pdf. Try a rotated, low-quality synthetic scan. Explain why OCR can be slower and less reliable.

## 4. Extract structured information: app/extraction.py and app/schema.py
The input is page text. The output is a typed Invoice with eight possible header fields (supplier, number, date, PO, currency, subtotal, tax and total), plus lines (SKU, description, quantity, unit cost and amount). The baseline uses labelled text and regular expressions. A missing or invalid field is null; do not make up a value.

For source evidence, the extractor keeps a quote, page number, source type, approximate boxes and average available OCR confidence. This confidence is about character recognition, **not** the probability that a field is semantically correct. Pydantic enforces dates, enums, numeric limits and allowed fields. A validated schema still cannot prove a value came from the document.

An optional OpenAI-compatible JSON candidate is handled in extract_invoice(). Enable only with fictional data and an API key in your environment. A system message asks for typed JSON and treats invoice content as untrusted. The program validates the JSON and independently checks label/value provenance before filling missing headers; it doesn't accept ungrounded line items or overwrite baseline fields. Errors fall back to the baseline. The default demo has no external calls, and this live-provider path was not tested.

Study task: trace baseline() and make_evidence(). Explain missing data vs low confidence. Try removing a label from a generated invoice. See why difficult layouts require improved table detection, key-value association and labelled training data. For a future extension, fine-tune LayoutLMv3 on an authorised varied document corpus with token boxes and evaluate on held-out supplier templates rather than claiming a trained transformer now.

## 5. Money validation and three-way matching: app/matching.py
Floating-point numbers can introduce representation errors, so invoice money is Decimal. Validate each line quantity × unit price against line total, sum lines for subtotal, and subtotal + tax against total within the defined tolerance. Check both validity and completeness.

Three-way match:
1. The **purchase order** is what the business agreed to buy (SKU, ordered quantity, unit price, supplier and currency).
2. The **receipt** is what staff recorded receiving physically.
3. The **invoice** is what the supplier requests payment for.

Compare supplier identity/currency, SKU, unit price, and aggregate per-SKU amounts. Respect prior approved quantities so multiple invoices cannot consume the same received stock. Missing order or receipt and discrepancies become findings. Blocking findings must be corrected before approval. Statistical review findings are advisory, not hard financial errors.

Study task: open 03-over-received.pdf and compare the receipt and invoice. Then inspect 04-total-error.pdf. Use the code, not a guessed percentage, to explain the matching tolerance. Explain why a valid invoice total is insufficient for payment approval.

## 6. Duplicates, transactions and concurrency: app/store.py
Byte-level duplicate prevention hashes uploaded bytes with SHA-256. A re-upload of exactly the same file reuses its record rather than creating a second job. A second PDF with different bytes but identical normalised supplier/invoice number is a semantic duplicate and must be evaluated. The demo also checks previous approved consumption of purchasing quantities on review.

A database transaction ensures the invoice state, validation result and audit history change together. SQLite serialises writes with BEGIN IMMEDIATE; PostgreSQL uses a transactional mutex for these decisions. Version numbers implement optimistic concurrency: if two reviewers open the same document, the second stale update receives HTTP 409, not a silent overwrite. Approval recomputes matching and duplicate checks inside the transaction, rather than trusting the dashboard's old result. Rejecting a duplicate permits the remaining record to be assessed.

Study task: submit the same file twice and check the ID; compare 01 and 06 (different file bytes, same invoice identity). Try reviewing with an old version. Explain the difference between idempotency and duplicate business logic.

## 7. Statistical anomaly detection: app/anomaly.py
Isolation Forest is an unsupervised model. Its random trees repeatedly select a feature and split range. Unusual samples tend to require fewer splits before they are isolated. The estimator's decision_function returns a relative score; negative means flagged relative to its fitted threshold. It is not a fraud probability.

The demo synthesises 700 normal invoice feature vectors using a fixed random seed. Four features:
- log(1 + invoice total): compresses a wide monetary range.
- tax/subtotal: relative tax amount.
- number of line items.
- log(1 + mean unit price): price distribution summary.

The model has 120 estimators, contamination 0.04 and random_state=42. The fixed contamination is a modelling choice, not the actual business fraud rate; it influences the classification threshold. Missing amounts or lines can make features unavailable. The model is cached in a process. Its flagged results prompt review and never override deterministic matching or assert fraud.

Study task: inspect the feature vector for the outlier. Modify a synthetic invoice's amounts and compare score, but remember the controls evaluate arithmetic separately. For real data, split by time and supplier, normalise/make currency-specific comparisons, validate against independently labelled anomalies, monitor drift, and measure precision, recall, false approval rate and human review burden.

## 8. Durable background processing: app/worker.py and app/store.py
OCR is CPU-heavy and slower than a web request. FastAPI accepts the upload quickly with HTTP 202, and the worker claims the job from a persistent queue. Processing leases expire so another attempt can recover work after a crash. Retries are bounded; known corrupt input is failed permanently. Job completion is checked against its active lease identity; stale workers cannot overwrite newer results. The worker can run separately from the API.

Typical states: queued → processing → ready/review/failed. Ready means no findings requiring review, **not approved**. Review requires a person. Both ready and review records can be assessed; approve only when blocking checks allow, or reject with a reason. A correction preserves a review record and revalidates.

Study task: queue several invoices, watch the processing state and audit, and read claim(), complete(), fail() and review(). Explain leases, at-least-once work and idempotent processing. An advanced scaling alternative would be a broker such as Redis/Celery or a cloud queue, with heartbeat, backpressure and dead-letter handling.

## 9. API and dashboard: app/main.py and app/static/
The API exposes resource-oriented routes. FastAPI validates body models and returns error responses for conflicts or unsupported inputs. The dashboard polls records, filters states, presents findings/source evidence, and lets a reviewer correct JSON or record a decision and note. Its browser text rendering treats filenames and invoice data as text, not HTML. The approved-only CSV includes spreadsheet formula-injection mitigation for untrusted strings.

Reference records are fictional and seeded in the database. Add genuinely new synthetic POs or receipts using the documented endpoints. A standalone optional shared bearer token is a demo access control—not individual identity, permissions or secure production authentication.

Study task: use Swagger UI to upload and review a file. Follow network requests in browser DevTools. Export and confirm rejected/unreviewed records do not appear. Explain 202, 400, 409 and 422 responses.

## 10. Evaluation, testing and reproducibility
scripts/generate_samples.py creates fictional PDFs and a scanned image/scan PDF, and manifest.json defines expected fields, lines and decision routing. scripts/evaluate.py runs extraction, business validation and anomaly scoring in a temporary test store and records per-case evidence. The gate checks minimum extraction and routing correctness and disallows an unsafe ready record.

Original local measured results: 64/64 header fields exact, 8/8 line sets exact, 8/8 expected routes, 17 passing automated tests. The records are **synthetic and constructed for the tested formats**. These are regression results, not evidence of 100% real-world extraction capability. The eight fields per record include deliberate missing fields. The anomaly model is also synthetic. See docs/benchmark-results.json for each case. A live HTTP smoke test also passed; use python -m scripts.smoke_http with port 8000 free to reproduce it. Browser interaction itself was not end-to-end tested.

Study task: read tests/test_pipeline.py. Run the gate. Introduce an incorrect expected total in an independent sample and observe failure. Think about how to construct a blind evaluation with document layouts, currency, quality, language, suppliers and out-of-distribution cases. Report field-level exact match, line alignment precision/recall, false acceptance and process latency separately—not one misleading accuracy score.

## 11. DevOps and system design
requirements.txt declares compatible package versions; CI compiles code, runs automated tests, gates regression and uploads a JSON evaluation artifact. GitHub Actions is configured, not yet run in a hosted repository. Docker installs OCR dependencies and creates a separate API and worker alongside PostgreSQL. SQLite was tested locally; the PostgreSQL/Compose configuration needs verification on a Docker-enabled machine. No public cloud deployment is claimed.

To grow beyond the demonstration: establish a real, consented dataset and held-out benchmark; introduce supplier/layout-specific extraction or document transformer; add calibrated confidence, model monitoring, tracing, model registry (e.g. MLflow), separate storage and queue infrastructure, identity/role enforcement, secrets manager, encryption, backups, rate limits, resource isolation and robust audit controls. Deploy only after security and user acceptance tests. Never use finance documents without permission.

## 12. Interview preparation

**How would you describe the project?**  
LedgerLens is an invoice processing and review prototype that extracts structured invoice records from PDFs and scans, validates monetary calculations and reconciles invoices against purchase orders and received goods. It checks duplicates and uses Isolation Forest for anomaly screening, while reviewers retain decision authority. The asynchronous queue persists jobs, the API exposes typed records and audit history, and automated regression tests check the entire pipeline on fictional examples.

**Why hybrid extraction instead of one LLM?**  
Native PDF text is efficient, OCR handles scans, deterministic extraction is reproducible, and model candidates can help with ambiguity. I require source evidence and typed values rather than trusting generated text. Our current optional LLM path only accepts grounded missing headers, and it has not been evaluated with a live provider yet.

**How do you prevent paying a duplicate?**  
A SHA-256 detects byte-identical uploads. Supplier and invoice identity identify different documents representing the same invoice. Transactional approval checks duplicates and purchasing quantities again before committing.

**Why Isolation Forest, not a classifier?**  
Reliable labelled fraud examples are scarce; unsupervised anomaly screening is a useful review signal. It cannot determine fraudulent intent. Here it is trained on fictional data; real training and threshold validation are future work.

**What was the hardest trade-off?**  
Avoiding false approval matters more than returning a field at any cost. Missing fields, arithmetic errors and reconciliation problems are surfaced to a reviewer. A flexible extractor can improve recall, but must not weaken financial controls.

**How would you scale it?**  
Split CPU-heavy worker processes from HTTP services, use durable queue/leases, object storage for documents, PostgreSQL for workflow, rate limit uploads, add observability and dedicated OCR workers. Revisit current serialised transaction design when scale requires fine-grained locking.

**What results can you honestly claim?**  
On eight purpose-built fictional regression invoices, 64 of 64 header values, 8 of 8 line sets and 8 of 8 routes matched the expected outputs. Automated tests passed. This is not independent real-world accuracy. Describe any extra tests you personally run and what you learn.

**What is your personal contribution?**  
This project was generated with AI assistance. Read and execute the code, implement your own change (e.g. improved layout extraction with tests), run a held-out synthetic benchmark yourself, and document what you changed. In interviews, accurately separate assistance from your own design, implementation, debugging and evaluation work.

### Suggested study schedule
- Day 1: run demo; draw the data flow; inspect a valid invoice and exceptions.
- Day 2: OCR, schema and extraction; add a new synthetic format/test.
- Day 3: matching, Decimal and duplicates; demonstrate a blocked approval.
- Day 4: ML features and model scoring; evaluate a changed distribution.
- Day 5: SQL queue, state transitions, worker recovery and review versioning.
- Day 6: API, frontend and approved export; run all tests and understand failures.
- Day 7: Docker (if available), CI troubleshooting, benchmark limits, practice the interview questions without reading answers.

Aim to understand, modify and explain the project rather than memorise it.
