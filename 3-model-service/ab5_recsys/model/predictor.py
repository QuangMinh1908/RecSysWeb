# -*- coding: utf-8 -*-
"""AB5 LightGBM predictor for the Shopee Temporal RecSys backend."""

import json
import os
from datetime import date, timedelta

import lightgbm as lgb
import numpy as np

R_SAMPLE = 0.25
CATS = ["ao_thun_nam", "chuot_khong_day", "sua", "tai_nghe_khong_day"]


class AB5Predictor:
    def __init__(self, model_dir=None):
        self.dir = model_dir or os.path.dirname(os.path.abspath(__file__))
        self.booster = lgb.Booster(model_file=os.path.join(self.dir, "model.txt"))
        self.schema = json.load(open(os.path.join(self.dir, "feature_schema.json"), encoding="utf-8"))
        self.dense_cols = self.schema["dense_cols"]
        z = np.load(os.path.join(self.dir, "product_text_embeddings.npz"))
        self.pid2emb = {int(p): np.asarray(e, dtype=np.float64) for p, e in zip(z["product_ids"], z["embeddings"])}
        self.profiles = np.load(os.path.join(self.dir, "persona_profiles.npy"))
        self.centroids = np.load(os.path.join(self.dir, "category_centroids.npy"))
        self.cats = list(np.load(os.path.join(self.dir, "category_order.npy"), allow_pickle=True))

    @staticmethod
    def _cos(a, b):
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na <= 1e-7:
            return 0.0
        return float(np.dot(a, b) / (na * (nb + 1e-7)))

    def build_features(self, req):
        t = date.fromisoformat(req["decision_date"])
        orig = float(req["original_price"])
        pid = int(req["persona_id"])
        cat = str(req["category"])
        cat_idx = self.cats.index(cat)
        item_id = int(req["item_id"])

        hist = []
        for s in req.get("snapshots_history", []):
            d = date.fromisoformat(s["snapshot_date"])
            if d < t:
                hist.append((d, s))
        hist.sort(key=lambda x: x[0])

        if not hist:
            d0 = t - timedelta(days=1)
            curr = {"price": orig, "discount_rate": 0.0, "sold_count": 0.0,
                    "rating_average": 0.0, "review_count": 0}
            prices = [orig]; soldv = [0.0]
            nsnap, velocity = 1, 0.0
        else:
            curr = hist[-1][1]
            prices = [float(s["price"]) for _, s in hist]
            soldv = [float(s["sold_count"]) for _, s in hist]
            nsnap = len(hist)
            velocity = max(0.0, soldv[-1] - soldv[-2]) if nsnap >= 2 else 0.0

        price = float(curr["price"])
        disc = float(curr.get("discount_rate", 0.0))
        sold = float(curr.get("sold_count", 0.0))
        rating = float(curr.get("rating_average", 0.0))
        review = float(curr.get("review_count", 0))
        minp, maxp, meanp = min(prices), max(prices), float(np.mean(prices))
        sold_first = soldv[0]

        price_ratio = float(np.clip(price / max(1000.0, orig), 0.1, 2.0))
        discount_norm = float(np.clip(disc / 100.0, 0.0, 1.0))
        vol = float((maxp - minp) / max(1000.0, minp))
        vel_norm = float(np.clip(np.log1p(max(0.0, velocity)) / 5.0, 0.0, 1.5))
        sold_log = float(np.clip(np.log1p(max(0.0, sold)) / 10.0, 0.0, 1.5))
        rating_norm = float(np.clip(rating / 5.0, 0.0, 1.0))
        review_log = float(np.clip(np.log1p(max(0.0, review)) / 8.0, 0.0, 1.5))
        growth = float(np.clip((sold - sold_first) / max(1.0, sold_first), -1.0, 5.0))
        snap_norm = float(min(nsnap, 10) / 10.0)
        has_reviews = float(review > 0)

        e = self.pid2emb.get(item_id, np.zeros(64))
        cat_cos = self._cos(e, self.centroids[cat_idx])
        per_cos = self._cos(e, self.profiles[pid])

        f = {
            "orig_price_log_norm": np.log1p(max(orig, 0.0)) / 15.0,
            "curr_price_log_norm": np.log1p(max(price, 0.0)) / 15.0,
            "price_ratio": price_ratio,
            "discount_norm": discount_norm,
            "is_flash_sale": float(disc >= 30.0),
            "is_min_price": float(price <= minp + 1e-5),
            "price_volatility": vol,
            "price_drift": price / max(1000.0, meanp),
            "sold_log_norm": sold_log,
            "velocity_norm": vel_norm,
            "sold_growth_rate": growth,
            "rating_norm": rating_norm,
            "review_log_norm": review_log,
            "has_reviews": has_reviews,
            "snapshot_count_norm": snap_norm,
            "persona_x_discount": float(pid == 0) * discount_norm,
            "persona_x_velocity": float(pid == 1) * np.log1p(max(0.0, velocity)),
            "persona_x_rating": float(pid == 2) * rating_norm,
            "persona_x_frugal": float(pid == 3) * (1.0 / (price / 100000.0 + 1.0)),
            "category_text_cosine": cat_cos,
            "persona_text_cosine": per_cos,
            "volatility_tier_id": 0 if vol <= 0.02 else (1 if vol <= 0.15 else 2),
        }
        return {c: float(f[c]) for c in self.dense_cols}

    def predict_from_features(self, features, threshold=0.5):
        x = np.asarray([features[c] for c in self.dense_cols], dtype=np.float32).reshape(1, -1)
        raw = float(self.booster.predict(x)[0])
        p = raw / (raw + (1 - raw) / R_SAMPLE + 1e-12)
        return {"p_click": round(p, 6), "decision": "CLICK" if p >= threshold else "PASS",
                "threshold": threshold, "model_version": "AB5_lightgbm", "raw_p": round(raw, 6)}

    def predict(self, req, threshold=0.5):
        return self.predict_from_features(self.build_features(req), threshold)
