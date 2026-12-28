"""Re-run a transparent, synthetic benchmark with actual document ingestion.

Reports field-level exact match, line item exact match, routing accuracy and latency.
The fixtures were designed for the baseline; this is not an unseen real-world test.
"""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import statistics
import tempfile
from app.config import Settings
from app.store import Store
from app.worker import run_one
from app.extraction import FIELDS

ROOT=Path(__file__).resolve().parents[1]

def numeric_equal(a,b):
    if a is None or b is None:
        return a is b
    return Decimal(str(a))==Decimal(str(b))

def compare_field(name,actual,expected):
    return numeric_equal(actual,expected) if name in ("subtotal","tax","total") else actual==expected

def compare_lines(a,b):
    if len(a)!=len(b): return False
    def key(x):
        return (x["sku"],x["description"],Decimal(x["quantity"]),Decimal(x["unit_price"]),Decimal(x["line_total"]))
    return sorted(map(key,a))==sorted(map(key,b))

def evaluate():
    cases=json.loads((ROOT/"samples/manifest.json").read_text())
    records=[]
    with tempfile.TemporaryDirectory() as directory:
        store=Store(Settings(data_dir=Path(directory),database_url="",llm_enabled=False))
        store.initialise()
        for sample in cases:
            result=store.upload(sample["file"],(ROOT/"samples"/sample["file"]).read_bytes())
            run_one(store)
            doc=store.get(result["id"])
            expected=sample["ground_truth"]
            actual=doc["invoice"] or {}
            checks={key:compare_field(key,actual.get(key),expected[key]) for key in FIELDS}
            records.append({"file":sample["file"],"expected_state":sample["expected_state"],"observed_state":doc["state"],
                "route_correct":sample["expected_state"]==doc["state"],"field_matches":checks,
                "line_items_exact":compare_lines(actual.get("lines",[]),expected["lines"]),
                "findings":[x["code"] for x in doc["findings"] or []],"elapsed_ms":doc["elapsed_ms"],
                "page_sources":[p["source"] for p in doc["pages"] or []]})
    n=len(records); fields=n*len(FIELDS); good=sum(sum(r["field_matches"].values()) for r in records)
    times=[r["elapsed_ms"] for r in records if r["elapsed_ms"] is not None]
    return {"dataset":"8 synthetic fixtures, not a real-world generalisation benchmark",
        "extractor":"offline baseline","documents":n,"header_fields_correct":good,"header_fields_total":fields,
        "header_exact_match":good/fields,"line_item_exact_documents":sum(r["line_items_exact"] for r in records),
        "routing_correct_documents":sum(r["route_correct"] for r in records),
        "per_field":{k:sum(r["field_matches"][k] for r in records)/n for k in FIELDS},
        "median_ms":round(statistics.median(times),2) if times else None,
        "finding_counts":dict(Counter(f for r in records for f in r["findings"])),"cases":records}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path)
    parser.add_argument("--gate",action="store_true",help="Fail if synthetic regression thresholds are missed.")
    args=parser.parse_args()
    report=evaluate()
    text=json.dumps(report,indent=2)+"\n"
    print(text)
    if args.output:
        args.output.parent.mkdir(exist_ok=True,parents=True)
        args.output.write_text(text)
    if args.gate and (report["header_exact_match"]<.95 or report["line_item_exact_documents"]<7 or report["routing_correct_documents"]<7
                      or any(r["observed_state"]=="ready" and r["expected_state"]=="review" for r in report["cases"])):
        raise SystemExit("Synthetic extraction/routing quality gate failed.")
if __name__=="__main__":
    main()
