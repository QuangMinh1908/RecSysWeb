# Dataset Loader Service (`service/load_dataset`)

Service hỗ trợ nạp tự động toàn bộ dữ liệu từ thư mục `dataset/` (tải từ Hugging Face) vào database PostgreSQL của dự án `ecommerce_recsys`.

## 0. Tải dữ liệu từ repo `DS300RecSys/Products` (private)

Repo `DS300RecSys/Products` là kho dữ liệu cào đầy đủ của nhóm (cần token HF có quyền đọc org `DS300RecSys`).
Thư mục chuẩn mà `import_to_db.py` đọc là `RecSysWeb/dataset/` (mặc định `BASE_DIR/dataset`).

```bash
export HF_TOKEN=hf_xxx                                # token Read, nhớ revoke sau khi dùng
python service/load_dataset/download_products.py      # tải CSV + image_index + ảnh (~800 MB)
python service/load_dataset/download_products.py --no-images   # bỏ ảnh (~55 MB)
python service/load_dataset/sync_products_dataset.py  # convert sang cấu trúc loader đọc
```

- `download_products.py` tải: `DATASET_MERGED/<cat>/{static,dynamic}_products.csv`, `image/image_index.csv`,
  `image/<category>/<id>.jpg`, `keywords/<keyword_id>/<YYYY-MM-DD>.csv` (bỏ `_listing`, `_detail`, `_raw.json`)
  và `README.md`; **không** tải `MODEL/` (gói M4_GRU cũ).
- `sync_products_dataset.py` (chỉ dùng stdlib):
  1. Sinh `dataset/keywords/ao-thun-nam/YYYY-MM-DD.csv` từ `DATASET_MERGED/ao_thun_nam`
     (repo không có keyword thô cho áo thun nam). Cột giảm giá của merged ao thun tên là `original_rate`,
     được đổi về `discount_rate`; ô trống thì tính `(1 - price/original_price)*100`.
  2. Sinh `dataset/image_index.csv` (`product_id, snapshot, image_file`) từ `dataset/image/image_index.csv`:
     repo không có cột `snapshot`, `image_file` tính từ `image/` → gán ảnh cho mọi ngày sản phẩm xuất hiện
     trong `keywords/`, và thêm tiền tố `image/` để `dataset_dir / image_file` đúng.
  3. In chẩn đoán lệch giữa `DATASET_MERGED` (3.086 sản phẩm khớp 100% embedding của model AB5) và keywords thô.

Sau đó chạy `./run.sh` (hoặc `import_to_db.py`) trên server có PostgreSQL như bình thường.

## 1. Cấu trúc dữ liệu đọc vào
- `dataset/image_index.csv`: Ánh xạ `(product_id, snapshot_date)` $\rightarrow$ đường dẫn ảnh thực tế.
- `dataset/keywords/`: Chứa các danh mục và file snapshot chuỗi ngày (`YYYY-MM-DD.csv`).
- `dataset/image/`: Kho ảnh sản phẩm.

## 2. Các bảng được cập nhật trong PostgreSQL (`recsys`)
1. **`keywords`**: Lưu danh mục sản phẩm (`keyword_id`, `display_name`).
2. **`items`**: Lưu thông tin sản phẩm tĩnh (`item_id`, `keyword_id`, `name`, `original_price`, `shop_name`, `image_path`, `imported_date`).
3. **`snapshots`**: Lưu chuỗi thời gian giá và hành vi (`item_id`, `snapshot_date`, `price`, `discount_rate`, `rating_average`, `review_count`, `sold_count`).
4. **`image_index`**: Lưu đường dẫn ảnh theo từng ngày.

## 3. Cách chạy nạp dữ liệu

```bash
# Cách 1: Dùng script 1 chạm
cd ~/Demo-Web/service/load_dataset
./run.sh

# Cách 2: Chạy trực tiếp bằng Python
/home/ds300/miniconda3/envs/recsys/bin/python import_to_db.py

# Tuỳ biến tham số nếu cần
/home/ds300/miniconda3/envs/recsys/bin/python import_to_db.py --db-name recsys --db-password 123456
```
