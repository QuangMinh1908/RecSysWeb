# -*- coding: utf-8 -*-
"""AB5_lightgbm predictor for the Shopee Temporal RecSys model service.

Logic is ported 1:1 from the packaged deployment (`model/predictor.py`).
Only additions: batch prediction and validation errors with clear messages.
"""

import json
import os
from datetime import date, timedelta

import lightgbm as lgb
import numpy as np

R_SAMPLE = 0.25
CATS = ["ao_thun_nam", "chuot_khong_day", "sua", "tai_nghe_khong_day"]
MODEL_VERSION = "AB5_lightgbm"
TIER_NAMES = {0: "Low", 1: "Medium", 2: "High"}


class AB5ValidationError(ValueError):
    """Request is valid JSON but outside what AB5_lightgbm was trained for."""


class AB5Predictor:
    def __init__(self, model_dir=None):
        self.dir = model_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "model")
        self.booster = lgb.Booster(model_file=os.path.join(self.dir, "model.txt"))
        self.schema = json.load(open(os.path.join(self.dir, "feature_schema.json"), encoding="utf-8"))
        self.dense_cols = self.schema["dense_cols"]
        z = np.load(os.path.join(self.dir, "product_text_embeddings.npz"))
        self.pid2emb = {int(p): np.asarray(e, dtype=np.float64) for p, e in zip(z["product_ids"], z["embeddings"])}
        self.profiles = np.load(os.path.join(self.dir, "persona_profiles.npy"))
        self.centroids = np.load(os.path.join(self.dir, "category_centroids.npy"))
        self.cats = [str(c) for c in np.load(os.path.join(self.dir, "category_order.npy"), allow_pickle=True)]

    @staticmethod
    def _cos(a, b):
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na <= 1e-7:
            return 0.0
        return float(np.dot(a, b) / (na * (nb + 1e-7)))

    def validate(self, req):
        """Validate + normalize a flat AB5 request. Returns normalized copy."""
        cat = str(req.get("category", ""))
        if cat not in self.cats:
            raise AB5ValidationError(
                f"Category '{cat}' không được AB5_lightgbm hỗ trợ. Chỉ hỗ trợ: {', '.join(self.cats)}"
            )
        try:
            pid = int(req["persona_id"]) % 5
            item_id = int(req["item_id"])
            orig = float(req["original_price"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AB5ValidationError(f"Trường bắt buộc thiếu hoặc sai định dạng: {exc}") from exc

        raw_date = req.get("decision_date")
        if raw_date:
            try:
                decision_date = date.fromisoformat(str(raw_date))
            except ValueError as exc:
                raise AB5ValidationError(f"decision_date phải có dạng YYYY-MM-DD, nhận: {raw_date!r}") from exc
        else:
            decision_date = None  # resolved from snapshots (or today) below

        snaps = []
        for s in req.get("snapshots_history") or []:
            try:
                d = date.fromisoformat(str(s["snapshot_date"]))
            except (KeyError, TypeError, ValueError) as exc:
                raise AB5ValidationError(f"snapshot_date không hợp lệ: {s.get('snapshot_date')!r}") from exc
            snaps.append((d, s))

        if decision_date is None:
            # Fallback for legacy clients: latest snapshot is treated as "yesterday".
            decision_date = (max(d for d, _ in snaps) + timedelta(days=1)) if snaps else date.today()

        return {
            "persona_id": pid,
            "category": cat,
            "item_id": item_id,
            "original_price": orig,
            "decision_date": decision_date.isoformat(),
            "snapshots_history": [s for _, s in sorted(snaps, key=lambda x: x[0])],
        }

    def build_features_and_meta(self, req):
        """Returns (features_dict, meta) for a flat AB5 request (same formula as the packaged predictor)."""
        req = self.validate(req)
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
            prices = [orig]
            soldv = [0.0]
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
        has_embedding = item_id in self.pid2emb
        tier_id = 0 if vol <= 0.02 else (1 if vol <= 0.15 else 2)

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
            "volatility_tier_id": float(tier_id),
        }

        meta = {
            "num_snapshots_used": nsnap if hist else 0,
            "has_embedding": has_embedding,
            "tier_id": tier_id,
            "volatility": vol,
            "latest_price": price,
            "original_price": orig,
            "discount_rate": disc,
            "first_price": prices[0],
        }
        return {c: float(f[c]) for c in self.dense_cols}, meta

    def build_features(self, req):
        return self.build_features_and_meta(req)[0]

    @staticmethod
    def _calibrate(raw):
        return raw / (raw + (1 - raw) / R_SAMPLE + 1e-12)

    def predict_many(self, reqs, threshold=0.5):
        """Vectorized prediction for a list of flat AB5 requests."""
        if not reqs:
            return []
        items = [self.build_features_and_meta(r) for r in reqs]
        X = np.asarray([[f[c] for c in self.dense_cols] for f, _ in items], dtype=np.float32)
        raws = np.asarray(self.booster.predict(X), dtype=np.float64).ravel()
        out = []
        for raw, (_, meta) in zip(raws, items):
            p = float(self._calibrate(float(raw)))
            out.append({
                "p_click": round(p, 6),
                "decision": "CLICK" if p >= threshold else "PASS",
                "threshold": threshold,
                "model_version": MODEL_VERSION,
                "raw_p": round(float(raw), 6),
                "meta": meta,
            })
        return out

    def predict_many_from_features(self, feats_list, threshold=0.5):
        """Predict directly from pre-built feature dicts (used for offline parity tests)."""
        X = np.asarray([[f[c] for c in self.dense_cols] for f in feats_list], dtype=np.float32)
        raws = np.asarray(self.booster.predict(X), dtype=np.float64).ravel()
        out = []
        for raw in raws:
            p = float(self._calibrate(float(raw)))
            out.append({
                "p_click": round(p, 6),
                "decision": "CLICK" if p >= threshold else "PASS",
                "threshold": threshold,
                "model_version": MODEL_VERSION,
                "raw_p": round(float(raw), 6),
            })
        return out

    def predict_from_features(self, features, threshold=0.5):
        return self.predict_many_from_features([features], threshold)[0]

    def predict(self, req, threshold=0.5):
        res = self.predict_many([req], threshold)[0]
        res.pop("meta", None)
        return res
