# ab5_recsys — AB5_lightgbm serving package

Model chính của `3-model-service` từ bản cập nhật này: **AB5_lightgbm** (LightGBM, 22 feature,
test AUC 0.90974, tốt nhất trong các thực nghiệm PORT/DS300). Thay thế M4_GRU trên cùng route
`/predict`, `/predict_batch` và giữ nguyên schema `PredictionRequest`/`PredictionResponse`.

## Nguồn artifact

Tải từ Hugging Face `DS300RecSys/DATA_FOR_SUMMARY_STATISTIC/models/` về `ab5_recsys/model/`:
`model.txt` (sha256 `a7d57d031c36cf1bf3abe31865ce8e16cdc3756414d160eb94bc8103db594e8f`),
`feature_schema.json`, `product_text_embeddings.npz`, `persona_profiles.npy`,
`category_centroids.npy`, `category_order.npy`, `predictor.py` (bản gốc), ví dụ + README gốc.

> Khi thay `model.txt` phải thay đồng bộ toàn bộ thư mục `model/` (schema, profiles, centroids, embeddings)
> vì chúng phải đến từ cùng một lần huấn luyện.

## Cấu trúc

```
ab5_recsys/
  predictor.py   AB5Predictor: validate + build_features (1:1 với model/predictor.py) + predict_many (vectorized)
  service.py     AB5Service: adapter PredictionRequest -> request AB5 phẳng -> PredictionResponse
  model/         artifact gốc từ HF (không sửa)
```

## Hợp đồng request

Giữ nguyên format cũ, thêm 1 trường optional:

```json
{
  "user": {"user_id": 1, "persona_id": 0, "preferred_category": "ao_thun_nam"},
  "product_static": {"item_id": 40581304901, "category": "ao_thun_nam", "original_price": 257745.0},
  "snapshots_history": [{"snapshot_date": "2026-10-14", "price": 257745.0, "discount_rate": 0, "sold_count": 0, "rating_average": 0, "review_count": 0}],
  "decision_date": "2026-10-15"
}
```

- `decision_date` (YYYY-MM-DD, optional): chỉ dùng snapshot có `snapshot_date < decision_date`, đúng quy ước lúc train.
  Nếu bỏ trống: lấy `max(snapshot_date) + 1 ngày` (hoặc hôm nay nếu không có snapshot).
  `SearchService` (Java) truyền `date` của lần tìm kiếm vào trường này.
- `product_static.category` bắt buộc thuộc 4 keyword: `ao_thun_nam`, `chuot_khong_day`, `sua`, `tai_nghe_khong_day`.
  Category khác (vd `laptop`) → HTTP 422; `HttpModelClient` bắt lỗi và tự fallback heuristic.
- `persona_id` được chuẩn hóa `% 5`. `user_id`, `brand_id`, `seller_id` không được model sử dụng.
- Sản phẩm không có trong `product_text_embeddings.npz` → vector 0 (cosine = 0), vẫn chạy bình thường;
  `temporal_signals.has_text_embedding = false` để audit.

## Response

Giữ nguyên `PredictionResponse`, thêm `raw_p` (optional, chỉ để audit):
`model_version = "AB5_lightgbm"`, `p_click` đã hiệu chỉnh negative downsampling 25%,
`price_volatility_tier` = Low/Medium/High theo `volatility_tier_id` (0/1/2).

## Chạy & rollback

```bash
pip install -r requirements.txt
# mặc định: AB5_lightgbm
uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1
# rollback M4_GRU:
MODEL_BACKEND=m4_gru uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1
```

`GET /health` trả `model`, `model_sha256`, `supported_categories`.

## Kiểm thử

```bash
python tests/test_ab5_offline.py
# kèm test set (tuỳ chọn):
python tests/test_ab5_offline.py --test-parquet <fresh_start/artifacts/s4_features/test.parquet> \
    --scores-npz <fresh_start/runs_ablation/AB5_lightgbm/scores.npz>
```

Kết quả mong đợi: example request ra `p_click = 0.022562`; 300 request ngẫu nhiên trùng khớp predictor gốc;
test AUC = 0.9097376203.
