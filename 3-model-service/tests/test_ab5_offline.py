# -*- coding: utf-8 -*-
"""Offline verification for AB5_lightgbm serving package.

Run from 3-model-service:
    python tests/test_ab5_offline.py [--test-parquet PATH] [--scores-npz PATH]
"""
import argparse
import importlib.util
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from ab5_recsys import AB5Predictor, AB5Service, AB5ValidationError
from shopee_temporal_recsys.schemas import PredictionRequest


def load_vendored():
    p = SERVICE_ROOT / "ab5_recsys" / "model" / "predictor.py"
    spec = importlib.util.spec_from_file_location("vendored_ab5_predictor", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.AB5Predictor(str(SERVICE_ROOT / "ab5_recsys" / "model"))


def test_example_and_parity():
    print("== 1. Example + parity with vendored predictor ==")
    model_dir = SERVICE_ROOT / "ab5_recsys" / "model"
    ours = AB5Predictor(str(model_dir))
    vend = load_vendored()
    ex_req = json.load(open(model_dir / "example_request.json", encoding="utf-8"))
    ex_out = json.load(open(model_dir / "example_output.json", encoding="utf-8"))["prediction"]
    got = ours.predict(ex_req)
    assert got["p_click"] == ex_out["p_click"], (got, ex_out)
    assert got["raw_p"] == ex_out["raw_p"], (got, ex_out)
    assert got["decision"] == ex_out["decision"]
    print("   example_request ->", got)

    rng = np.random.RandomState(7)
    cats = ours.cats
    ids = list(ours.pid2emb.keys())
    mismatches = 0
    for i in range(300):
        n = int(rng.randint(0, 6))
        t0 = date(2026, 11, 20)
        snaps = []
        for k in range(n):
            d = t0 - timedelta(days=int(rng.randint(-2, 20)))
            snaps.append({
                "snapshot_date": d.isoformat(),
                "price": float(rng.randint(15000, 600000)),
                "discount_rate": float(rng.randint(0, 80)),
                "sold_count": float(rng.randint(0, 50000)),
                "rating_average": float(round(rng.uniform(0, 5), 1)),
                "review_count": int(rng.randint(0, 3000)),
            })
        snaps.sort(key=lambda s: s["snapshot_date"])
        req = {
            "persona_id": int(rng.randint(0, 5)),
            "category": cats[int(rng.randint(0, 4))],
            "item_id": int(ids[int(rng.randint(0, len(ids)))] if rng.rand() < 0.8 else 999999999),
            "original_price": float(rng.randint(15000, 600000)),
            "decision_date": t0.isoformat(),
            "snapshots_history": snaps,
        }
        a = ours.predict(req)
        b = vend.predict(req)
        if a != b:
            mismatches += 1
            print("   MISMATCH", req, a, b)
    assert mismatches == 0, f"{mismatches} mismatches vs vendored predictor"
    print("   300 random requests: identical to vendored predictor")

    # decision_date fallback: no decision_date == max(snapshot_date)+1
    req2 = dict(ex_req)
    req2.pop("decision_date")
    assert ours.predict(req2) == ours.predict(ex_req), "fallback decision_date mismatch"
    print("   decision_date fallback (max snapshot + 1d) OK")


def test_service_adapter():
    print("== 2. Service adapter (PredictionRequest -> PredictionResponse) ==")
    svc = AB5Service(str(SERVICE_ROOT / "ab5_recsys" / "model"))
    model_dir = SERVICE_ROOT / "ab5_recsys" / "model"
    ex = json.load(open(model_dir / "example_request.json", encoding="utf-8"))
    preq = PredictionRequest(
        user={"user_id": 1, "persona_id": ex["persona_id"], "preferred_category": ex["category"]},
        product_static={"item_id": ex["item_id"], "name": "test", "category": ex["category"],
                        "brand_id": 0, "seller_id": 0, "original_price": ex["original_price"]},
        snapshots_history=ex["snapshots_history"],
        decision_date=ex["decision_date"],
    )
    res = svc.predict_one(preq)
    print("   ", res.model_dump())
    assert res.p_click == 0.022562 and res.raw_p == 0.084526
    assert res.model_version == "AB5_lightgbm" and res.decision == "PASS"
    assert res.num_snapshots_used == 2
    assert res.price_volatility_tier == "High"
    assert res.temporal_signals["latest_price_vnd"] == 257745.0

    # batch with 3 personas, same products -> same shape, vectorized
    reqs = []
    for pid in (0, 1, 2):
        p = preq.model_copy(deep=True)
        p.user.persona_id = pid
        reqs.append(p)
    batch = svc.predict_batch(reqs)
    assert len(batch) == 3 and [b.item_id for b in batch] == [ex["item_id"]] * 3
    print("   batch p_click by persona 0/1/2:", [b.p_click for b in batch])

    # no snapshots -> listing fallback, still works
    p_none = preq.model_copy(deep=True)
    p_none.snapshots_history = []
    r_none = svc.predict_one(p_none)
    assert 0.0 <= r_none.p_click <= 1.0 and r_none.num_snapshots_used == 0
    print("   no snapshots ->", r_none.p_click, r_none.price_volatility_tier)

    # unsupported category -> AB5ValidationError
    p_bad = preq.model_copy(deep=True)
    p_bad.product_static.category = "laptop"
    try:
        svc.predict_one(p_bad)
        raise AssertionError("expected AB5ValidationError")
    except AB5ValidationError as e:
        print("   unsupported category ->", e)

    # persona normalized with % 5
    p9 = preq.model_copy(deep=True)
    p9.user.persona_id = 9  # 9 % 5 = 4
    p4 = preq.model_copy(deep=True)
    p4.user.persona_id = 4
    assert svc.predict_one(p9).p_click == svc.predict_one(p4).p_click
    print("   persona_id 9 normalized to 4 OK")


def test_testset_auc(test_parquet, scores_npz):
    print("== 3. Test-set AUC from fresh_start s4_features/test.parquet ==")
    import pandas as pd
    from sklearn.metrics import roc_auc_score
    df = pd.read_parquet(test_parquet)
    model_dir = SERVICE_ROOT / "ab5_recsys" / "model"
    schema = json.load(open(model_dir / "feature_schema.json", encoding="utf-8"))
    cols = schema["dense_cols"]
    ours = AB5Predictor(str(model_dir))
    X = df[cols].values.astype(np.float32)
    raw = np.asarray(ours.booster.predict(X), dtype=np.float64).ravel()
    p = raw / (raw + (1 - raw) / 0.25 + 1e-12)
    auc = roc_auc_score(df["y_click"].values, p)
    print(f"   rows={len(df)}  test_auc={auc:.10f}  (expected 0.9097376203)")
    assert abs(auc - 0.9097376203045436) < 1e-6, auc
    if scores_npz and os.path.exists(scores_npz):
        z = np.load(scores_npz)
        print("   scores.npz keys:", list(z.keys()))
        if "p" in z:
            diff = float(np.max(np.abs(z["p"] - p)))
            print(f"   max |p - scores.npz['p']| = {diff:.3e}")
            assert diff < 1e-5, diff


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-parquet", default=None)
    ap.add_argument("--scores-npz", default=None)
    args = ap.parse_args()
    test_example_and_parity()
    test_service_adapter()
    if args.test_parquet and os.path.exists(args.test_parquet):
        test_testset_auc(args.test_parquet, args.scores_npz)
    else:
        print("== 3. skipped (no --test-parquet) ==")
    print("\nALL AB5 OFFLINE CHECKS PASSED")
