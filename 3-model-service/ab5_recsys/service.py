# -*- coding: utf-8 -*-
"""Adapter between the existing FastAPI contract (PredictionRequest/PredictionResponse)
and the AB5_lightgbm predictor. Keeps the HTTP contract used by the Java backend."""

import hashlib
import logging
import os
from datetime import date, timedelta
from typing import Dict, Any, List, Optional, Tuple

from shopee_temporal_recsys.schemas import PredictionRequest, PredictionResponse

from .predictor import AB5Predictor, AB5ValidationError, MODEL_VERSION, TIER_NAMES

log = logging.getLogger("ab5_recsys")


class AB5Service:
    def __init__(self, model_dir: Optional[str] = None):
        self.predictor = AB5Predictor(model_dir)
        model_txt = os.path.join(self.predictor.dir, "model.txt")
        with open(model_txt, "rb") as fh:
            self.model_sha256 = hashlib.sha256(fh.read()).hexdigest()
        log.info("Loaded %s from %s (sha256=%s)", MODEL_VERSION, self.predictor.dir, self.model_sha256[:16])

    @staticmethod
    def _to_flat(req: PredictionRequest) -> Dict[str, Any]:
        u = req.user
        s = req.product_static
        flat = {
            "persona_id": u.persona_id,
            "category": s.category,
            "item_id": s.item_id,
            "original_price": s.original_price,
            "decision_date": req.decision_date or None,
            "snapshots_history": [
                {
                    "snapshot_date": snap.snapshot_date,
                    "price": snap.price,
                    "discount_rate": snap.discount_rate,
                    "sold_count": snap.sold_count,
                    "rating_average": snap.rating_average,
                    "review_count": snap.review_count,
                }
                for snap in (req.snapshots_history or [])
            ],
        }
        return flat

    @staticmethod
    def _signals(flat: Dict[str, Any], meta: Dict[str, Any]) -> Dict[str, Any]:
        """Same signal keys the frontend already receives from the old model."""
        snaps = []
        if flat.get("decision_date"):
            t = date.fromisoformat(flat["decision_date"])
            snaps = sorted(
                [(date.fromisoformat(s["snapshot_date"]), s) for s in flat["snapshots_history"]
                 if date.fromisoformat(s["snapshot_date"]) < t],
                key=lambda x: x[0],
            )
        if snaps:
            first_p = float(snaps[0][1]["price"])
            latest_p = float(snaps[-1][1]["price"])
            if latest_p < first_p * 0.85:
                trend = "Giảm sâu"
            elif latest_p > first_p * 1.1:
                trend = "Tăng giá"
            else:
                trend = "Ổn định"
            latest_disc = float(snaps[-1][1].get("discount_rate", 0.0))
        else:
            latest_p = float(flat["original_price"])
            latest_disc = 0.0
            trend = "Ổn định"
        return {
            "price_trend": trend,
            "latest_price_vnd": latest_p,
            "original_price_vnd": float(flat["original_price"]),
            "discount_pct": latest_disc,
            "volatility_percentage": round(meta["volatility"] * 100.0, 2),
            "has_text_embedding": meta["has_embedding"],
            "raw_p": None,  # filled per item
        }

    def _to_response(self, flat, res, threshold):
        meta = res["meta"]
        signals = self._signals(flat, meta)
        signals["raw_p"] = res["raw_p"]
        return PredictionResponse(
            item_id=int(flat["item_id"]),
            p_click=float(res["p_click"]),
            decision=res["decision"],
            threshold=threshold,
            model_version=MODEL_VERSION,
            num_snapshots_used=int(meta["num_snapshots_used"]),
            price_volatility_tier=TIER_NAMES[meta["tier_id"]],
            temporal_signals=signals,
            raw_p=float(res["raw_p"]),
        )

    def score_requests(self, requests: List[PredictionRequest], threshold: float = 0.5) -> List[PredictionResponse]:
        """Validate + build flat requests first; raises AB5ValidationError if any is unsupported."""
        flats = [self._to_flat(r) for r in requests]
        # Validate up front so a batch fails cleanly (HTTP 422) instead of half-scoring.
        normalized = [self.predictor.validate(f) for f in flats]
        results = self.predictor.predict_many(normalized, threshold=threshold)
        return [self._to_response(f, res, threshold) for f, res in zip(normalized, results)]  # normalized has resolved decision_date

    def predict_one(self, req: PredictionRequest, threshold: float = 0.5) -> PredictionResponse:
        return self.score_requests([req], threshold)[0]

    def predict_batch(self, requests: List[PredictionRequest], threshold: float = 0.5) -> List[PredictionResponse]:
        return self.score_requests(requests, threshold)
