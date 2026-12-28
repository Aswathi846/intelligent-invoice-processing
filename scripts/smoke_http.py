"""Run on a free local port 8000 with dependencies installed; starts a temporary SQLite demo."""
import os,subprocess,tempfile,time,httpx
with tempfile.TemporaryDirectory() as data:
 env={**os.environ,"DATA_DIR":data,"DATABASE_URL":"","LLM_ENABLED":"false","API_TOKEN":""}
 server=subprocess.Popen(["python","-m","app.dev"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:
  with httpx.Client(base_url="http://127.0.0.1:8000",trust_env=False,timeout=5) as c:
   for _ in range(50):
    try:
     if c.get("/health").status_code==200:break
    except httpx.HTTPError:time.sleep(.2)
   else:raise RuntimeError("server not started")
   assert c.get("/").status_code==200
   assert c.get("/static/app.js").status_code==200
   assert c.get("/static/style.css").status_code==200
   for sample in c.get("/api/samples").json():
    r=c.post("/api/samples/"+sample["file"]);assert r.status_code==202,r.text
   for _ in range(80):
    m=c.get("/api/metrics").json()
    if m["processed"]==8:break
    time.sleep(.25)
   assert m["counts"]=={"ready":2,"review":6},m
   docs=c.get("/api/documents").json()
   for name,decision in [("06-duplicate-number.pdf","reject"),("01-valid.pdf","approve")]:
    d=next(x for x in docs if x["filename"]==name)
    r=c.post("/api/documents/"+d["id"]+"/review",json={"version":d["version"],"decision":decision,"reviewer":"Test Reviewer","note":"Synthetic demonstration"})
    assert r.status_code==200,r.text
    assert r.json()["state"]=={"approve":"approved","reject":"rejected"}[decision]
   assert len(c.get("/api/reference").json()["purchase_orders"])==3
   assert "INV-1001" in c.get("/api/export").text
   assert len(c.get("/api/export").text.splitlines())==2
   print("Live HTTP smoke test passed: static assets, 8 queued and processed, 6 routed to review, reject duplicate, approve original, PO records and approved CSV.")
 finally:
  server.terminate();server.wait(timeout=10)
