#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tải dữ liệu cần cho DB / demo từ repo Hugging Face private `DS300RecSys/Products`
về thư mục chuẩn `RecSysWeb/dataset/` (đúng đường dẫn `import_to_db.py` đọc).

Chỉ tải phần cần dùng (không tải _listing/_detail/_raw.json, không tải MODEL/):
  - DATASET_MERGED/<category>/static_products.csv + dynamic_products.csv
  - image/image_index.csv  (sau khi tải, chạy sync_products_dataset.py để convert)
  - image/<category>/<id>.jpg
  - keywords/<keyword_id>/<YYYY-MM-DD>.csv  (bảng cuối ngày; bỏ _listing/_detail)
  - README.md (tham khảo)

Cách dùng:
  export HF_TOKEN=hf_xxx            # token Read của org DS300RecSys
  python service/load_dataset/download_products.py
  python service/load_dataset/download_products.py --no-images   # bỏ qua ảnh (~743 MB)
  python service/load_dataset/download_products.py --token hf_xxx

Sau khi tải xong, chạy:
  python service/load_dataset/sync_products_dataset.py
để sinh `dataset/image_index.csv` (có cột snapshot) và bổ sung các file ngày
còn thiếu cho keyword `ao_thun_nam` từ DATASET_MERGED.
"""
import argparse
import os
import sys
from pathlib import Path

REPO_ID = "DS300RecSys/Products"
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent.parent          # .../RecSysWeb
DEFAULT_DEST = PROJECT_ROOT / "dataset"

BASE_PATTERNS = [
    "README.md",
    "DATASET_MERGED/*/*.csv",
    "image/image_index.csv",
    "keywords/*/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].csv",
]
IMAGE_PATTERNS = [
    "image/*/*.jpg",
]


def main() -> int:
    # Console Windows mặc định cp1252 -> ép UTF-8 để in tiếng Việt không lỗi
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Tải dataset DS300RecSys/Products về RecSysWeb/dataset")
    ap.add_argument("--dest", default=str(DEFAULT_DEST), help="Thư mục đích (mặc định: RecSysWeb/dataset)")
    ap.add_argument("--token", default=os.environ.get("HF_TOKEN"), help="HF token (hoặc đặt env HF_TOKEN)")
    ap.add_argument("--no-images", action="store_true", help="Không tải ảnh (tiết kiệm ~743 MB)")
    ap.add_argument("--skip-download", action="store_true", help="Bỏ qua bước tải, chỉ in thống kê")
    args = ap.parse_args()

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)

    try:
        from huggingface_hub import snapshot_download, HfApi
    except ImportError:
        print("Thiếu huggingface_hub. Cài bằng: pip install huggingface_hub", file=sys.stderr)
        return 2

    patterns = list(BASE_PATTERNS) + ([] if args.no_images else IMAGE_PATTERNS)

    if not args.skip_download:
        print(f"[*] Repo: {REPO_ID} (private) -> {dest}")
        print(f"[*] Patterns: {len(patterns)} mục")
        snapshot_download(
            repo_id=REPO_ID,
            repo_type="dataset",
            local_dir=str(dest),
            allow_patterns=patterns,
            token=args.token,
        )

    # Dọn metadata cache của huggingface_hub trong local_dir (nếu có)
    hf_meta = dest / ".cache"
    if hf_meta.exists():
        import shutil
        shutil.rmtree(hf_meta, ignore_errors=True)

    # Thống kê nhanh những gì đang có
    print("\n=== Đã có trong", dest, "===")
    for sub in ["DATASET_MERGED", "keywords", "image"]:
        p = dest / sub
        if not p.exists():
            print(f"  {sub:14} (chưa có)")
            continue
        files = [f for f in p.rglob("*") if f.is_file() and f.name != ".gitkeep"]
        size = sum(f.stat().st_size for f in files)
        print(f"  {sub:14} {len(files):5} file  {size / 1024 / 1024:8.1f} MB")
    idx = dest / "image" / "image_index.csv"
    if idx.exists():
        print(f"  image/image_index.csv  {idx.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
