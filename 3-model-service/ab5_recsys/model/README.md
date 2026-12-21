# AB5_lightgbm — gói triển khai backend

Mô hình LightGBM có **test AUC cao nhất** trong các thực nghiệm (0,9097, seed 42). Gói này chứa toàn bộ file cần thiết để dự báo xác suất click từ request của website.

## 1. Danh sách file

| File | Vai trò |
|---|---|
| `model.txt` | Booster LightGBM đã train (`lgb.Booster(model_file=...)`) |
| `feature_schema.json` | Tên và thứ tự đúng của 22 feature đầu vào |
| `predictor.py` | Lớp `AB5Predictor`: dựng feature từ request và dự báo |
| `product_text_embeddings.npz` | Embedding SBERT 64-d theo `item_id` |
| `persona_profiles.npy` | Vector profile 5 persona (tính từ train split) |
| `category_centroids.npy` | Vector centroid 4 ngành hàng |
| `category_order.npy` | Thứ tự category: ao_thun_nam, chuot_khong_day, sua, tai_nghe_khong_day |
| `example_request.json` | Request mẫu |
| `example_output.json` | 22 feature và kết quả dự báo của request mẫu |
| `run_example.py` | Script chạy thử request mẫu |

## 2. Cài đặt

```bash
pip install lightgbm numpy pandas
```

Không cần torch. Không dùng chung với package `shopee_temporal_recsys` hiện tại — model đó là architecture khác.

## 3. Dùng nhanh

```bash
python run_example.py
```

Hoặc trong backend:

```python
from predictor import AB5Predictor

model = AB5Predictor("/path/to/AB5_lightgbm")
result = model.predict({
    "persona_id": 2,
    "category": "chuot_khong_day",
    "item_id": 50015415035,
    "original_price": 259000.0,
    "decision_date": "2026-11-20",
    "snapshots_history": [
        {"snapshot_date": "2026-11-10", "price": 259000, "discount_rate": 0,
         "sold_count": 0, "rating_average": 4.9, "review_count": 100},
        {"snapshot_date": "2026-11-19", "price": 199000, "discount_rate": 23,
         "sold_count": 40000, "rating_average": 4.9, "review_count": 8823}
    ]
})
```

## 4. Định dạng request

- `persona_id`: `0–4` (`user_id % 5`).
- `category`: một trong 4 keyword ở `category_order.npy`.
- `item_id`: id sản phẩm Shopee; nếu không có embedding thì dùng vector 0.
- `original_price`: giá gốc, đơn vị VND.
- `decision_date`: ngày ra quyết định, `YYYY-MM-DD`.
- `snapshots_history`: danh sách snapshot **cũ → mới**. Mỗi snapshot có `snapshot_date`, `price`, `discount_rate` (%), `sold_count`, `rating_average`, `review_count`.

Chỉ các snapshot có `snapshot_date < decision_date` được dùng. Nếu không có snapshot nào, wrapper tạo listing snapshot tại `decision_date − 1` với `price = original_price`, các tín hiệu còn lại bằng 0 — đúng quy ước lúc huấn luyện.

## 5. Định dạng output

```json
{
  "p_click": 0.022562,
  "decision": "PASS",
  "threshold": 0.5,
  "model_version": "AB5_lightgbm",
  "raw_p": 0.084526
}
```

`raw_p` là xác suất LightGBM trả ra trên dữ liệu đã downsample 25% negative. `p_click` là xác suất đã đảo lại bằng công thức:

\[
p = \frac{p_{\text{raw}}}{p_{\text{raw}} + (1-p_{\text{raw}})/0{,}25}
\]

Backend nên dùng `p_click`, không dùng `raw_p`, để so với threshold.

## 6. Gợi ý tích hợp

1. Copy cả folder này vào service.
2. Load `AB5Predictor` một lần lúc startup, không load lại mỗi request.
3. Tạo route riêng, ví dụ `POST /predict_ab5`, giữ nguyên route `/predict` cũ để không phá client hiện tại.
4. Validate `persona_id` và `category` trước khi gọi; category ngoài 4 keyword nên trả lỗi rõ ràng.
5. Log `model_version`, `p_click`, `decision` và hash của `model.txt` để audit.

## 7. Lưu ý

- Chỉ 4 keyword như Training; không có `laptop`.
- AB5 chạy **1 seed**, ECE = 0,0359 > 0,02: xếp hạng tốt nhưng xác suất kém calibrate hơn TransformerCross (ECE 0,0133). Nếu hệ thống cần xác suất chính xác, cân nhắc dùng AB13 hoặc hiệu chỉnh thêm.
- Nếu thay `model.txt`, phải thay đồng bộ `feature_schema.json`, `persona_profiles.npy`, `category_centroids.npy` và embedding — các file này phải đến từ cùng một lần huấn luyện.
