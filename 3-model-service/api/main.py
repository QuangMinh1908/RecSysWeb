"""
API Service Layer for Shopee Temporal RecSys.

Primary model: AB5_lightgbm (package `ab5_recsys`, served on the existing routes
/predict and /predict_batch with the same request/response contract).
Legacy model M4_GRU (package `shopee_temporal_recsys`) is kept as a rollback
option: set env MODEL_BACKEND=m4_gru to serve it instead.
"""
import os
import sys
from pathlib import Path
from typing import List, Dict, Any
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

# Ensure 3-model-service directory is on Python sys.path
SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

# Chỉ import schema Pydantic (không kéo theo torch của M4_GRU).
# Predictor M4_GRU được import lười trong load_model_instance() khi MODEL_BACKEND=m4_gru.
from shopee_temporal_recsys.schemas import (
    PredictionRequest,
    PredictionResponse,
    UserProfile,
    ProductStaticInfo,
    ProductSnapshot
)
from ab5_recsys import AB5Service, AB5ValidationError

BACKEND = os.environ.get("MODEL_BACKEND", "ab5").strip().lower()

app = FastAPI(
    title="Shopee Temporal RecSys API Service",
    description="API layer serving the Shopee Temporal RecSys click prediction model.",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global predictor instances (only the active one is loaded)
ab5_service: AB5Service = None
legacy_predictor = None  # ShopeeTemporalRecSysPredictor (chỉ nạp khi MODEL_BACKEND=m4_gru)


@app.on_event("startup")
def load_model_instance():
    global ab5_service, legacy_predictor
    if BACKEND == "m4_gru":
        from shopee_temporal_recsys.predictor import ShopeeTemporalRecSysPredictor
        weights_path = SERVICE_ROOT / "shopee_temporal_recsys" / "weights_m4_gru.pt"
        model_file = str(weights_path) if weights_path.exists() else None
        legacy_predictor = ShopeeTemporalRecSysPredictor(
            model_path=model_file,
            compressor_name="M4_GRU"
        )
        print(f"[API Layer] MODEL_BACKEND=m4_gru (legacy). Loaded weights from: {weights_path}")
        return

    model_dir = SERVICE_ROOT / "ab5_recsys" / "model"
    ab5_service = AB5Service(str(model_dir))
    print(f"[API Layer] MODEL_BACKEND=ab5. Loaded AB5_lightgbm sha256={ab5_service.model_sha256} from: {model_dir}")


@app.get("/health")
def health_check():
    if BACKEND == "m4_gru":
        return {
            "status": "healthy",
            "service": "api-layer",
            "model": "M4_GRU" if legacy_predictor is not None else "none",
            "backend": "m4_gru",
            "version": "2.0.0"
        }
    return {
        "status": "healthy",
        "service": "api-layer",
        "model": "AB5_lightgbm" if ab5_service is not None else "none",
        "backend": "ab5",
        "model_version": "AB5_lightgbm",
        "model_sha256": ab5_service.model_sha256 if ab5_service is not None else None,
        "supported_categories": ab5_service.predictor.cats if ab5_service is not None else [],
        "version": "2.0.0"
    }


def _score_one(request: PredictionRequest) -> PredictionResponse:
    if BACKEND == "m4_gru":
        if legacy_predictor is None:
            raise HTTPException(status_code=503, detail="Mô hình AI chưa sẵn sàng.")
        return legacy_predictor.predict_one(request)
    if ab5_service is None:
        raise HTTPException(status_code=503, detail="Mô hình AI chưa sẵn sàng.")
    try:
        return ab5_service.predict_one(request)
    except AB5ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/predict", response_model=PredictionResponse)
def predict_item(request: PredictionRequest):
    """Predict single item CTR given user profile, product static info, and snapshot history."""
    return _score_one(request)


@app.post("/predict_batch", response_model=List[PredictionResponse])
def predict_batch_items(requests: List[PredictionRequest]):
    """Batch predict multiple items for a user (single vectorized booster.predict call)."""
    if BACKEND == "m4_gru":
        if legacy_predictor is None:
            raise HTTPException(status_code=503, detail="Mô hình AI chưa sẵn sàng.")
        return [legacy_predictor.predict_one(req) for req in requests]
    if ab5_service is None:
        raise HTTPException(status_code=503, detail="Mô hình AI chưa sẵn sàng.")
    try:
        return ab5_service.predict_batch(requests)
    except AB5ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
