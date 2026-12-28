"use strict";
const $ = id => document.getElementById(id);
const labels = { queued: "Queued", processing: "Processing", ready: "Ready for approval", review: "Needs attention", approved: "Approved", rejected: "Rejected", failed: "Failed" };
const fields = [["supplier", "Supplier"], ["invoice_number", "Invoice number"], ["invoice_date", "Invoice date"], ["po_number", "Purchase order"], ["currency", "Currency"], ["subtotal", "Subtotal"], ["tax", "VAT / tax"], ["total", "Total"]];
const lineFields = [["sku", "SKU"], ["description", "Description"], ["quantity", "Quantity"], ["unit_price", "Unit price"], ["line_total", "Amount"]];
let token = "", docs = [], refs = null, selected = null, current = null, activeView = "queue", dirty = false, loading = false, reviewing = false, selectSeq = 0;
let previewPage = 1, pageCount = 1, previewSeq = 0, previewURL = null, overlayAllowed = false, activeEvidence = null, activeField = null, previewReady = false;

function node(tag, cls, content) { const el = document.createElement(tag); if (cls) el.className = cls; if (content !== undefined) el.textContent = content; return el }
function button(label, cls, fn) { const b = node("button", cls, label); b.type = "button"; b.onclick = fn; return b }
function pill(state) { return node("span", "pill " + (labels[state] ? state : "neutral"), labels[state] || state) }
function notice(msg, error = false) { $("notice").hidden = false; $("notice").className = "notice" + (error ? " error" : ""); $("notice").textContent = msg }
function clearNotice() { $("notice").hidden = true }
async function api(path, opts = {}) { const headers = new Headers(opts.headers || {}); if (token) headers.set("Authorization", "Bearer " + token); if (typeof opts.body === "string") headers.set("Content-Type", "application/json"); const res = await fetch(path, { ...opts, headers }); if (!res.ok) { let msg = "Request failed (" + res.status + ")"; try { const x = await res.json(); msg = typeof x.detail === "string" ? x.detail : JSON.stringify(x.detail) } catch { } throw new Error(msg) } return res }
const json = async (path, opts) => (await api(path, opts)).json();
function currency(inv) { if (!inv || inv.total == null) return "—"; try { return new Intl.NumberFormat("en-GB", { style: "currency", currency: inv.currency || "GBP" }).format(Number(inv.total)) } catch { return String(inv.total) } }
function fmt(value) { return value == null ? "—" : String(value) }
function date(value) { return new Date(value).toLocaleString("en-GB") }
function section(title, description) { const s = node("section", "panel detail-section"); s.append(node("h2", "", title)); if (description) s.append(node("p", "subtext", description)); return s }
function details(label, value) { const d = node("details"); d.append(node("summary", "", label), node("pre", "", value)); return d }
function table(headers, rows, cls = "") { const wrap = node("div", "table-scroll"), t = node("table", cls), thead = node("thead"), tr = node("tr"); for (const h of headers) tr.append(node("th", "", h)); thead.append(tr); t.append(thead); const body = node("tbody"); for (const values of rows) { const r = node("tr"); for (const v of values) { const td = node("td"); if (v instanceof Node) td.append(v); else td.textContent = fmt(v); r.append(td) } body.append(r) } t.append(body); wrap.append(t); return wrap }

function drawQueue() {
  const q = $("query").value.toLowerCase(), filter = $("filter").value, body = $("invoice-rows"); body.replaceChildren();
  const visible = docs.filter(d => (!filter || d.state === filter) && [d.filename, d.invoice?.supplier, d.invoice?.invoice_number].join(" ").toLowerCase().includes(q));
  for (const d of visible) {
    const tr = node("tr"); tr.tabIndex = 0; tr.setAttribute("aria-label", "Review " + (d.invoice?.invoice_number || d.filename));
    const title = node("td"); title.append(node("span", "invoice-title", d.invoice?.invoice_number || d.filename), node("span", "invoice-sub", d.invoice?.supplier || d.filename));
    const status = node("td"); status.append(pill(d.state));
    const findings = d.findings || [], check = node("td", "check-summary" + (findings.length ? " warn" : ""), findings.length ? findings.length + " finding" + (findings.length === 1 ? "" : "s") : d.invoice ? "No issues reported" : "Awaiting extraction");
    const open = node("td"); const arrow = button("→", "row-action", e => { e.stopPropagation(); select(d.id) }); arrow.setAttribute("aria-label", "Open " + (d.invoice?.invoice_number || d.filename)); open.append(arrow);
    tr.append(title, node("td", "value", currency(d.invoice)), status, check, open);
    tr.onclick = () => select(d.id); tr.onkeydown = e => { if (e.target === tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); select(d.id) } }; body.append(tr);
  }
  $("queue-empty").hidden = visible.length !== 0;
  $("queue-empty").querySelector("h3").textContent = docs.length ? "No matching invoices" : "No invoices yet";
  $("queue-empty").querySelector("p").textContent = docs.length ? "Try a different search or status filter." : "Upload a PDF or image, or use the eight fictional demo invoices to explore the review flow.";
  $("empty-samples").hidden = docs.length > 0; $("rows-count").textContent = visible.length + " of " + docs.length + " recent records";
  document.querySelectorAll(".stat[data-filter]").forEach(el => { el.classList.toggle("active", el.dataset.filter === filter); el.setAttribute("aria-pressed", String(el.dataset.filter === filter)) })
}
function metrics(m) {
  const c = m.counts || {}; for (const [id, value] of [["total-count", m.total], ["ready-count", c.ready || 0], ["review-count", c.review || 0], ["approved-count", c.approved || 0], ["processed-count", m.processed], ["p50", m.p50_ms == null ? "—" : (m.p50_ms / 1000).toFixed(2) + "s"], ["p95", m.p95_ms == null ? "—" : (m.p95_ms / 1000).toFixed(2) + "s"]]) $(id).textContent = value;
  const bars = $("metric-bars"); bars.replaceChildren(); for (const state of Object.keys(labels)) { const row = node("div", "bar-row"); row.append(node("span", "", labels[state])); const track = node("div", "bar-track"), fill = node("div", "bar-fill"); fill.style.width = (m.total ? ((c[state] || 0) / m.total * 100) : 0) + "%"; track.append(fill); row.append(track, node("strong", "", c[state] || 0)); bars.append(row) }
}
async function refresh() {
  if (loading) return; loading = true;
  try {
    const [ds, m] = await Promise.all([json("/api/documents"), json("/api/metrics")]); docs = ds; metrics(m); drawQueue(); $("connection").textContent = "API connected"; $("connection-dot").classList.add("online");
    if (activeView === "review" && selected && !dirty && !reviewing) { const row = docs.find(x => x.id === selected); if (row && current && row.version !== current.version) await show(selected, false) }
  } catch (e) { $("connection").textContent = "API unavailable"; $("connection-dot").classList.remove("online"); notice(e.message, true) } finally { loading = false }
}
function confirmLeave() { return !reviewing && (!dirty || confirm("Discard unsaved invoice edits?")) }
function navigate(view, force = false) {
  if (!force && activeView === "review" && !confirmLeave()) return false;
  if (activeView === "review" && view !== "review") { dirty = false; selected = null; current = null; selectSeq++; releasePreview() }
  activeView = view; document.querySelectorAll(".nav").forEach(b => { const active = b.dataset.view === (view === "review" ? "queue" : view); b.classList.toggle("active", active); if (active) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current") });
  for (const v of ["queue", "review", "reference", "metrics"]) $(v + "-view").hidden = v !== view;
  if (view === "reference") references(); if (view === "metrics") refresh(); window.scrollTo(0, 0); return true;
}
async function select(id) {
  if (!confirmLeave()) return; dirty = false; selected = id; current = null; activeEvidence = null; activeField = null; previewPage = 1; pageCount = 1; releasePreview();
  $("review-name").textContent = "Invoice review"; $("review-subtitle").textContent = ""; $("review-total").textContent = "—"; $("detail-status").className = "pill neutral"; $("detail-status").textContent = "Loading"; $("timeline").replaceChildren();
  $("detail").replaceChildren(node("section", "panel empty", "Loading invoice details…")); $("evidence-caption").textContent = "Select a source link beside an extracted field to see its supporting text.";
  navigate("review", true); await show(id, true);
}
function releasePreview() {
  previewSeq++; previewReady = false; overlayAllowed = false; $("paper").hidden = true; $("preview-image").removeAttribute("src"); $("highlights").replaceChildren();
  if (previewURL) URL.revokeObjectURL(previewURL); previewURL = null; $("preview-message").hidden = false; $("preview-message").textContent = "Loading document…"; $("preview-stage").classList.remove("zoomed"); $("zoom").textContent = "Zoom in";
}
function pageControls() { $("page-label").textContent = "Page " + previewPage + " of " + pageCount; $("prev-page").disabled = previewPage <= 1; $("next-page").disabled = previewPage >= pageCount }
function drawHighlights() {
  const layer = $("highlights");
  layer.replaceChildren();

  if (!previewReady || !overlayAllowed || !activeEvidence ||
    activeEvidence.page !== previewPage) return;

  for (const box of activeEvidence.boxes || []) {
    if (!Array.isArray(box) || box.length !== 4 ||
      box.some(x => !Number.isFinite(x))) continue;

    const [left, top, right, bottom] =
      box.map(x => Math.max(0, Math.min(1, x)));

    if (right <= left || bottom <= top) continue;

    const rect = node("span", "highlight");

    rect.style.left = (left * 100) + "%";
    rect.style.top = (top * 100) + "%";
    rect.style.width = ((right - left) * 100) + "%";
    rect.style.height = ((bottom - top) * 100) + "%";

    layer.append(rect);
  }
}
async function loadPreview(page) {
  if (!selected) return; const id = selected, seq = ++previewSeq; previewReady = false; overlayAllowed = false; previewPage = page; pageControls(); $("paper").hidden = true; $("highlights").replaceChildren(); $("preview-message").hidden = false; $("preview-message").textContent = "Loading document…";
  try {
    const response = await api("/api/documents/" + encodeURIComponent(id) + "/preview?page=" + page), blob = await response.blob();
    if (seq !== previewSeq || id !== selected) return;
    const url = URL.createObjectURL(blob); if (previewURL) URL.revokeObjectURL(previewURL); previewURL = url;
    pageCount = Number(response.headers.get("X-Page-Count")) || 1; overlayAllowed = response.headers.get("X-Evidence-Overlay") === "1";
    const img = $("preview-image");
    img.onload = () => { if (seq !== previewSeq) return; previewReady = true; $("paper").hidden = false; $("preview-message").hidden = true; drawHighlights(); pageControls(); if (activeEvidence) describeEvidence() };
    img.onerror = () => { if (seq === previewSeq) { $("preview-message").hidden = false; $("preview-message").textContent = "Preview could not be displayed." } };
    img.src = url; pageControls();
  } catch (e) { if (seq === previewSeq) { $("preview-message").textContent = e.message; $("preview-message").hidden = false; pageControls() } }
}
function describeEvidence() {
  if (!activeEvidence) return; const ev = activeEvidence;
  const suffix = previewReady && previewPage === ev.page && !overlayAllowed ? " · Highlight unavailable for this page orientation" : ev.boxes?.length ? " · Highlighted text tokens are approximate" : " · No geometric evidence available";
  $("evidence-caption").textContent = "Source, page " + ev.page + ": " + ev.quote + suffix;
}
function focusEvidence(key, ev) {
  activeEvidence = ev; activeField = key; document.querySelectorAll(".source-button").forEach(b => b.classList.toggle("active", b.dataset.field === key)); describeEvidence();
  if (previewPage !== ev.page) { loadPreview(ev.page) } else drawHighlights();
  if (window.matchMedia("(max-width:760px)").matches) document.querySelector(".document-panel").scrollIntoView({ behavior: "smooth", block: "start" });
}
function drawTimeline(d) {
  const stages = $("timeline"); stages.replaceChildren();
  const processed = !!d.invoice, final = ["approved", "rejected"].includes(d.state);
  const stepStates = [["Received", "done"], ["Extract & check", processed ? "done" : d.state === "failed" ? "current" : d.state === "processing" ? "current" : ""], [d.state === "review" ? "Resolve exceptions" : "Human review", final ? "done" : processed ? "current" : ""], [d.state === "rejected" ? "Rejected" : d.state === "approved" ? "Approved" : "Decision recorded", final ? "done" : ""]];
  for (let i = 0; i < stepStates.length; i++) { const [title, state] = stepStates[i]; const li = node("li", state); li.append(node("span", "step-icon", state === "done" ? "✓" : i + 1), node("span", "", title)); stages.append(li) }
}
function makeFindings(d) {
  const sec = section("Review summary", "The system checks arithmetic, purchase records, duplicates and unusual patterns.");
  const fs = d.findings || [];
  if (!fs.length) { const ok = node("div", "finding ok"); ok.append(node("strong", "", "No issues reported"), node("p", "", "The current validation checks passed. Confirm the original document before approving.")); sec.append(ok) }
  for (const f of fs) {
    const item = node("div", "finding " + f.severity); item.append(node("strong", "", f.severity === "block" ? "Must resolve before approval" : f.severity === "review" ? "Review recommended" : "Information"), node("p", "", f.message)); sec.append(item)
  }
  const a = d.anomaly; if (a?.score != null) { const risk = node("p", "risk", "Isolation Forest · " + (a.flagged ? "Unusual pattern detected" : "No unusual pattern detected") + " · Model score " + a.score + ". This is not a fraud probability."); sec.append(risk) }
  return sec;
}
function makeFields(d, editable) {
  const sec = section("Extracted fields", "Compare each field with the original invoice. Source links show supporting text."), grid = node("div", "fields");
  for (const [key, label] of fields) {
    const wrap = node("div", "field"), l = node("label", "", label); l.htmlFor = "field-" + key; let input;
    if (key === "currency" && editable) { input = node("select"); for (const v of ["", "GBP", "USD", "EUR"]) { const o = node("option", "", v || "Select currency"); o.value = v; input.append(o) } } else { input = node("input"); input.readOnly = !editable; if (key === "invoice_date" && editable) input.type = "date"; if (["subtotal", "tax", "total"].includes(key)) input.inputMode = "decimal" }
    input.id = "field-" + key; input.value = d.invoice[key] ?? ""; input.oninput = () => { if (editable) dirty = true }; wrap.append(l, input);
    const source = node("div", "field-source"), ev = d.evidence?.[key];
    if (ev) { const b = button("↗ " + (ev.source === "ocr" ? "OCR" : "PDF text") + " · p." + ev.page, "source-button", () => focusEvidence(key, ev)); b.dataset.field = key; source.append(b); if (ev.confidence != null) source.append(node("span", "", Math.round(ev.confidence * 100) + "% OCR")) }
    else source.append(node("span", "", d.invoice[key] == null ? "Not extracted" : "No source / manually corrected"));
    wrap.append(source); grid.append(wrap)
  } sec.append(grid); return sec;
}
function makeLines(d, editable) {
  const sec = section("Line items", editable ? "Edit individual invoice rows directly if needed." : "Recorded invoice line items.");
  const wrap = node("div", "table-scroll"), t = node("table", "line-table"), head = node("thead"), hr = node("tr"); for (const [, label] of lineFields) hr.append(node("th", "", label)); if (editable) hr.append(node("th", "", "")); head.append(hr); t.append(head);
  const body = node("tbody"); body.id = "line-rows"; t.append(body); wrap.append(t); sec.append(wrap);
  const add = line => {
    const row = node("tr");
    for (const [key, label] of lineFields) { const cell = node("td"); if (editable) { const input = node("input", key); input.value = line[key] ?? ""; input.dataset.key = key; input.setAttribute("aria-label", label); if (["quantity", "unit_price", "line_total"].includes(key)) input.inputMode = "decimal"; input.oninput = () => { dirty = true }; cell.append(input) } else cell.textContent = fmt(line[key]); row.append(cell) }
    if (editable) { const td = node("td"), remove = button("×", "remove-line", () => { row.remove(); dirty = true }); remove.setAttribute("aria-label", "Remove line item"); td.append(remove); row.append(td) } body.append(row)
  };
  for (const line of d.invoice.lines || []) add(line);
  if (editable) { const actions = node("div", "line-actions"); actions.append(button("+ Add line item", "button secondary", () => { if (body.children.length >= 150) { notice("Maximum 150 line items.", true); return } add({}); dirty = true })); sec.append(actions) } return sec;
}
function makeMatch(d) {
  const sec = section("Three-way matching", "Compare this invoice with the original purchase order and goods receipts. Prior approved bills also affect the server's remaining-quantity checks.");
  const po = refs?.purchase_orders?.find(x => x.po_number === d.invoice.po_number);
  if (!refs) { sec.append(node("p", "risk", "Purchase records unavailable. See the server findings above.")); return sec }
  if (!po) { sec.append(node("div", "finding block", "No matching purchase order found for " + (d.invoice.po_number || "this invoice") + ".")); return sec }
  sec.append(node("p", "subtext", po.po_number + " · " + po.supplier + " · " + po.currency));
  const ordered = new Map(po.lines.map(x => [x.sku.toUpperCase(), x])), received = new Map(), billed = new Map();
  for (const r of refs.receipts.filter(x => x.po_number === po.po_number)) for (const l of r.lines) { const k = l.sku.toUpperCase(); received.set(k, (received.get(k) || 0) + Number(l.received)) }
  for (const l of d.invoice.lines || []) { const k = l.sku.toUpperCase(); billed.set(k, (billed.get(k) || 0) + Number(l.quantity)) }
  const rows = []; for (const sku of new Set([...ordered.keys(), ...billed.keys()])) { const qty = billed.get(sku) || 0, o = ordered.get(sku), r = received.get(sku) || 0, bad = !o || qty > Number(o.quantity) || qty > r; rows.push([sku, o?.quantity ?? "—", r, node("span", bad ? "match-bad" : "", qty), bad ? "Check" : "Within quantity"]) }
  sec.append(table(["SKU", "Ordered", "Received", "Billed here", "Quantity"], rows, "match-table")); sec.append(node("p", "risk", "This table compares current quantities only; supplier, unit-price, currency and previously approved invoice checks are in the review summary."));
  return sec;
}
function makeDecision(d) {
  const form = section("Record your decision", "Your name and explanation become part of the audit trail."); form.classList.add("decision-panel"); const who = node("div", "field"), reviewer = node("input"); reviewer.id = "reviewer"; reviewer.placeholder = "Your name"; reviewer.maxLength = 80; reviewer.oninput = () => { dirty = true };
  const whoLabel = node("label", "", "Reviewer name"); whoLabel.htmlFor = "reviewer"; who.append(whoLabel, reviewer);
  const why = node("div", "field"), note = node("textarea"); note.id = "reason"; note.rows = 2; note.maxLength = 1000; note.placeholder = "Explain what you verified or corrected"; note.oninput = () => { dirty = true };
  const noteLabel = node("label", "", "Decision note"); noteLabel.htmlFor = "reason"; why.append(noteLabel, note); form.append(who, why);
  const blocked = (d.findings || []).some(f => f.severity === "block");
  form.append(node("p", "decision-hint", blocked ? "Resolve blocking checks and save corrections to re-run validation. Approval is blocked until those checks pass." : "Review the source document before approval. An AI anomaly warning requires human assessment, not automatic rejection."));
  const actions = node("div", "action-row"); actions.append(button("Save corrections", "button secondary", () => review("save")), button("Reject", "button danger", () => review("reject"))); const approve = button("Approve invoice", "button primary", () => review("approve")); approve.disabled = blocked; actions.append(approve); form.append(actions); return form;
}
function makeAudit(d) {
  const sec = section("Activity & source text");
  for (const event of [...(d.audit || [])].reverse()) { const a = node("div", "audit"); a.append(node("strong", "", event.event_type.replaceAll("_", " ")), node("small", "", event.actor + " · " + date(event.created_at))); if (event.details?.note) a.append(node("p", "", event.details.note)); if (Object.keys(event.details?.changes || {}).length) a.append(details("Field changes", JSON.stringify(event.details.changes, null, 2))); sec.append(a) }
  for (const page of d.pages || []) sec.append(details("Page " + page.number + " full extracted text (" + (page.source === "ocr" ? "OCR" : "PDF") + ")", page.text)); return sec;
}
async function show(id, initial = false) {
  const seq = ++selectSeq;
  try {
    const d = await json("/api/documents/" + encodeURIComponent(id)); if (id !== selected || seq !== selectSeq || activeView !== "review") return;
    if (!refs && d.invoice) { try { refs = await json("/api/reference") } catch { } if (id !== selected || seq !== selectSeq) return }
    if (dirty && !initial) return;
    current = d; $("review-name").textContent = d.invoice?.invoice_number || d.filename; $("review-subtitle").textContent = (d.invoice?.supplier ? d.invoice.supplier + " · " : "") + d.filename; $("review-total").textContent = currency(d.invoice); $("detail-status").className = "pill " + d.state; $("detail-status").textContent = labels[d.state] || d.state;
    $("preview-label").textContent = d.filename; drawTimeline(d);
    const box = $("detail"); box.replaceChildren();
    if (!d.invoice) { box.append(node("div", "panel empty", d.error || "Extraction is in progress. The details will update automatically.")); }
    else { const editable = ["ready", "review"].includes(d.state); box.append(makeFindings(d), makeFields(d, editable), makeMatch(d), makeLines(d, editable)); if (editable) box.append(makeDecision(d)); else if (d.reviewer) { const decision = section("Recorded decision"); decision.append(node("p", "", labels[d.state] + " by " + d.reviewer), node("p", "subtext", d.decision_note || "")); box.append(decision) } box.append(makeAudit(d)) }
    if (initial) await loadPreview(1); else if (activeField && d.evidence?.[activeField]) focusEvidence(activeField, d.evidence[activeField]); else { activeField = null; activeEvidence = null; drawHighlights(); $("evidence-caption").textContent = "Select a source link beside an extracted field." }
  } catch (e) { if (id === selected && seq === selectSeq) { notice(e.message, true); $("detail").replaceChildren(node("div", "panel empty", e.message)) } }
}
async function review(decision) {
  if (reviewing || !current) return; const id = selected, reviewer = $("reviewer")?.value.trim(), note = $("reason")?.value.trim();
  if (!reviewer || reviewer.length < 2 || !note || note.length < 3) { notice("Enter a reviewer name (at least 2 characters) and a decision note (at least 3).", true); return }
  const req = { decision, reviewer, note, version: current.version };
  if (decision !== "reject") { req.invoice = {}; for (const [key] of fields) req.invoice[key] = $("field-" + key).value.trim() || null; req.invoice.lines = [...$("line-rows").children].map(row => Object.fromEntries([...row.querySelectorAll("input")].map(i => [i.dataset.key, i.value.trim()]))) }
  if (decision === "reject" && !confirm("Reject this invoice? Unsaved field edits will not be applied.")) return;
  if (decision === "approve" && !confirm("Approve this invoice after verifying the original document?")) return;
  reviewing = true; const controls = [...$("detail").querySelectorAll("button,input,select,textarea")].map(el => [el, el.disabled]); controls.forEach(([el]) => el.disabled = true);
  try { await json("/api/documents/" + encodeURIComponent(id) + "/review", { method: "POST", body: JSON.stringify(req) }); dirty = false; refs = null; notice(decision === "save" ? "Corrections saved. Validation has been run again." : decision === "approve" ? "Invoice approved. It is now available in the CSV export." : "Invoice rejected."); await show(id, false); await refresh() }
  catch (e) { notice(e.message, true); controls.forEach(([el, disabled]) => el.disabled = disabled) } finally { reviewing = false }
}
async function upload(files) {
  if (!files.length) return; let first = null;
  try { for (const file of files) { const form = new FormData(); form.append("file", file); const r = await json("/api/documents", { method: "POST", body: form }); first ??= r.id; notice(r.duplicate ? "Exact duplicate already exists; opened original record." : "Queued " + file.name) } await refresh(); if (first) await select(first) } catch (e) { notice(e.message, true) } finally { $("upload").value = "" }
}
async function samples() {
  if ($("samples").disabled) return; for (const id of ["samples", "empty-samples"]) $(id).disabled = true;
  try { const items = await json("/api/samples"); for (const item of items) await json("/api/samples/" + encodeURIComponent(item.file), { method: "POST" }); $("filter").value = ""; $("query").value = ""; notice(items.length + " demo invoices queued. Open any invoice to inspect it; existing files are reused."); await refresh() } catch (e) { notice(e.message, true) } finally { for (const id of ["samples", "empty-samples"]) $(id).disabled = false }
}
async function references() {
  const root = $("reference-content"); try { refs = await json("/api/reference"); root.replaceChildren(); for (const po of refs.purchase_orders) { const card = node("article", "panel reference-card"); card.append(node("h2", "", po.po_number), node("p", "", po.supplier + " · " + po.currency)); const rows = po.lines.map(l => [l.sku, l.quantity, refs.receipts.filter(r => r.po_number === po.po_number).flatMap(r => r.lines).filter(x => x.sku === l.sku).reduce((sum, x) => sum + Number(x.received), 0), l.unit_price]); card.append(table(["SKU", "Ordered", "Received", "Unit price"], rows)); root.append(card) } } catch (e) { notice(e.message, true) }
}
document.querySelectorAll(".nav").forEach(b => b.onclick = () => { if (navigate(b.dataset.view)) clearNotice() });
document.querySelectorAll(".stat[data-filter]").forEach(b => b.onclick = () => { $("filter").value = b.dataset.filter; drawQueue() });
$("back").onclick = () => { if (navigate("queue")) clearNotice() }; $("upload").onchange = e => upload(e.target.files); $("samples").onclick = samples; $("empty-samples").onclick = samples; $("refresh").onclick = refresh; $("query").oninput = drawQueue; $("filter").onchange = drawQueue;
$("prev-page").onclick = () => { if (previewPage > 1) loadPreview(previewPage - 1) }; $("next-page").onclick = () => { if (previewPage < pageCount) loadPreview(previewPage + 1) }; $("zoom").onclick = () => { const zoomed = $("preview-stage").classList.toggle("zoomed"); $("zoom").textContent = zoomed ? "Zoom out" : "Zoom in" };
$("token-button").onclick = () => $("token-dialog").showModal(); $("save-token").onclick = () => { token = $("token").value; $("token").value = ""; refs = null; refresh(); if (activeView === "review" && selected && !dirty) show(selected, true) };
$("export").onclick = async () => { try { const r = await api("/api/export"), blob = await r.blob(), url = URL.createObjectURL(blob), a = node("a"); a.href = url; a.download = "approved-invoices.csv"; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000) } catch (e) { notice(e.message, true) } };
window.addEventListener("beforeunload", e => { if (dirty) { e.preventDefault(); e.returnValue = "" } if (previewURL) URL.revokeObjectURL(previewURL) });
refresh(); setInterval(refresh, 2500);
