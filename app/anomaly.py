"""Reproducible Isolation Forest trained on synthetic normal invoice history."""
from functools import lru_cache
from decimal import Decimal
import numpy as np
from sklearn.ensemble import IsolationForest
from app.schema import Invoice, Finding

FEATURES=["log_total","tax_ratio","line_count","log_average_unit_price"]

def features(invoice: Invoice):
    if not invoice.total or not invoice.subtotal or invoice.tax is None or not invoice.lines:
        return None
    return np.array([np.log1p(float(invoice.total)),float(invoice.tax/invoice.subtotal),
        len(invoice.lines),np.log1p(float(sum(x.unit_price for x in invoice.lines)/Decimal(len(invoice.lines))))])

@lru_cache(1)
def model():
    rng=np.random.default_rng(42)
    rows=[]
    for _ in range(700):
        n=int(rng.integers(1,9))
        price=rng.lognormal(3.1,.65,n)
        qty=rng.integers(1,13,n)
        subtotal=float(np.sum(price*qty))
        tax=float(rng.choice([0,.05,.2],p=[.12,.08,.8]))
        rows.append([np.log1p(subtotal*(1+tax)),tax,n,np.log1p(price.mean())])
    clf=IsolationForest(n_estimators=120,contamination=.04,random_state=42,n_jobs=1)
    return clf.fit(np.array(rows))

def score(invoice: Invoice):
    features_=features(invoice)
    if features_ is None:
        return {"score":None,"flagged":False,"model":"iforest-synthetic-v1","reason":"insufficient data"},[]
    estimator=model()
    value=float(estimator.decision_function(features_.reshape(1,-1))[0])
    flagged=value<0
    result={"score":round(value,5),"flagged":flagged,"model":"iforest-synthetic-v1","features":dict(zip(FEATURES,map(float,features_)))}
    findings=[Finding(code="statistical_anomaly",severity="review",message="Invoice differs from synthetic normal invoice patterns; human assessment required.")] if flagged else []
    return result,findings
