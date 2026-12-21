"""Shopee Temporal RecSys (legacy M4_GRU) package.

`model` / `predictor` cần PyTorch nên được nạp LƯỜI (lazy) — chỉ khi thực sự
truy cập. Nhờ vậy các module chỉ dùng schema Pydantic (ví dụ serving AB5
LightGBM, không cài torch) vẫn import `shopee_temporal_recsys.schemas` được.
"""
from .schemas import (
    ProductSnapshot, ProductStaticInfo, UserProfile,
    PredictionRequest, PredictionResponse
)

__version__ = "1.0.0"
__all__ = [
    "ProductSnapshot",
    "ProductStaticInfo",
    "UserProfile",
    "PredictionRequest",
    "PredictionResponse",
    "MultiStreamFusionRecSysModel",
    "ShopeeTemporalRecSysPredictor"
]


def __getattr__(name):
    if name == "MultiStreamFusionRecSysModel":
        from .model import MultiStreamFusionRecSysModel
        return MultiStreamFusionRecSysModel
    if name == "ShopeeTemporalRecSysPredictor":
        from .predictor import ShopeeTemporalRecSysPredictor
        return ShopeeTemporalRecSysPredictor
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
