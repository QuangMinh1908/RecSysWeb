#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Đồng bộ dữ liệu tải từ `DS300RecSys/Products` (sau download_products.py) về cấu trúc
mà `import_to_db.py` đọc được, và xử lý các phần thiếu/lệch:

  1. Sinh `dataset/keywords/ao-thun-nam/YYYY-MM-DD.csv` từ `DATASET_MERGED/ao_thun_nam`
     (repo Products không có thư mục keyword thô cho áo thun nam).
  2. Sinh `dataset/image_index.csv` (cột product_id, snapshot, image_file) từ
     `dataset/image/image_index.csv` của repo (repo không có cột snapshot, image_file
     tính từ `image/`), gán ảnh cho mọi snapshot mà sản phẩm xuất hiện.
  3. In chẩn đoán lệch giữa DATASET_MERGED (3.086 sản phẩm khớp model AB5) và
     keywords thô (sản phẩm/ngày thiếu, id trùng category).

Cách dùng (chạy sau download_products.py, bất kỳ Python 3.10+ nào, chỉ cần stdlib):
  python service/load_dataset/sync_products_dataset.py
  python service/load_dataset/sync_products_dataset.py --dataset-dir <duong_dan>
"""
import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent.parent
DEFAULT_DATASET_DIR = PROJECT_ROOT / "dataset"

CATS = ["ao_thun_nam", "chuot_khong_day", "sua", "tai_nghe_khong_day"]
# Tên thư mục keyword thô trong repo Products (chưa có normalize_keyword_id)
RAW_KEYWORD_DIRS = ["chuot-khong-day-a2ac", "sua-0e3e", "tai-nghe-khong-day-ab2d"]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SYNTH_HEADER = [
    "id", "name", "price", "original_price", "discount_rate", "rating_average",
    "review_count", "sold_count", "seller_id", "seller_name", "brand_name",
    "category_id", "thumbnail_url", "main_image_url", "keyword", "keyword_id",
    "created_at_snapshot",
]
CAT_TO_DISPLAY = {
    "ao_thun_nam": "Áo Thun Nam",
    "chuot_khong_day": "Chuột Không Dây",
    "sua": "Sữa & Bỉm",
    "tai_nghe_khong_day": "Tai Nghe Không Dây",
}


def read_csv(path: Path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def num_str(v: str):
    """Chuẩn hoá số: '58000.0' -> '58000', giữ phần thập phân nếu có."""
    v = (v or "").strip()
    if not v:
        return ""
    try:
        f = float(v)
    except ValueError:
        return v
    if f.is_integer():
        return str(int(f))
    return ("%.4f" % f).rstrip("0").rstrip(".")


def to_float(v):
    try:
        return float((v or "").strip())
    except ValueError:
        return None


def synth_ao_thun(dataset_dir: Path) -> dict:
    """Sinh keywords/ao-thun-nam/YYYY-MM-DD.csv từ DATASET_MERGED/ao_thun_nam."""
    merged = dataset_dir / "DATASET_MERGED" / "ao_thun_nam"
    st_path, dy_path = merged / "static_products.csv", merged / "dynamic_products.csv"
    out_dir = dataset_dir / "keywords" / "ao-thun-nam"
    result = {"written": 0, "rows": 0, "items": 0, "dates": []}
    if not st_path.exists() or not dy_path.exists():
        print("  [!] Không thấy DATASET_MERGED/ao_thun_nam -> bỏ qua sinh keyword áo thun")
        return result

    static = {r["id"].strip(): r for r in read_csv(st_path)}
    dynamic = read_csv(dy_path)
    by_date = defaultdict(list)
    for r in dynamic:
        d = (r.get("created_at_snapshot") or "").strip()
        if DATE_RE.match(d):
            by_date[d].append(r)

    out_dir.mkdir(parents=True, exist_ok=True)
    seen_ids = set()
    for d in sorted(by_date):
        rows_out = []
        for r in by_date[d]:
            item_id = r["id"].strip()
            s = static.get(item_id)
            if s is None:
                continue
            orig = to_float(s.get("original_price"))
            price = to_float(r.get("price"))
            # DATASET_MERGED ao_thun_nam đặt tên cột giảm giá là `original_rate`
            disc_raw = (r.get("discount_rate") or r.get("original_rate") or "").strip()
            disc = to_float(disc_raw)
            if disc is None:
                disc = (1.0 - price / orig) * 100.0 if (price and orig) else 0.0
            rows_out.append({
                "id": item_id,
                "name": (s.get("name") or "").strip(),
                "price": num_str(r.get("price")),
                "original_price": num_str(s.get("original_price")) or num_str(r.get("price")),
                "discount_rate": num_str(str(max(0.0, min(100.0, disc)))),
                "rating_average": num_str(r.get("rating_average")),
                "review_count": num_str(r.get("review_count")),
                "sold_count": num_str(r.get("sold_count")),
                "seller_id": num_str(r.get("seller_id")),
                "seller_name": (s.get("seller_name") or "").strip(),
                "brand_name": (s.get("brand_name") or "").strip(),
                "category_id": (s.get("category") or "").strip(),
                "thumbnail_url": "",
                "main_image_url": "",
                "keyword": CAT_TO_DISPLAY["ao_thun_nam"],
                "keyword_id": "ao_thun_nam",
                "created_at_snapshot": d,
            })
            seen_ids.add(item_id)
        if not rows_out:
            continue
        out_path = out_dir / f"{d}.csv"
        with open(out_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SYNTH_HEADER)
            w.writeheader()
            w.writerows(rows_out)
        result["written"] += 1
        result["rows"] += len(rows_out)
        result["dates"].append(d)
    result["items"] = len(seen_ids)
    print(f"  [ao_thun_nam] Đã sinh {result['written']} file ngày ({result['dates'][0] if result['dates'] else '-'} .. {result['dates'][-1] if result['dates'] else '-'}), "
          f"{result['rows']} snapshot, {result['items']} sản phẩm -> {out_dir}")
    return result


def scan_keyword_dates(dataset_dir: Path):
    """Trả về dates_by_id: {item_id: set(date)} và ids_by_kw_dir."""
    dates_by_id = defaultdict(set)
    ids_by_dir = defaultdict(set)
    kw_root = dataset_dir / "keywords"
    if not kw_root.exists():
        return dates_by_id, ids_by_dir
    for cat_dir in sorted(p for p in kw_root.iterdir() if p.is_dir()):
        for p in sorted(cat_dir.glob("????-??-??.csv")):
            if not DATE_RE.match(p.stem):
                continue
            for r in read_csv(p):
                item_id = (r.get("id") or r.get("item_id") or "").strip()
                if item_id:
                    dates_by_id[item_id].add(p.stem)
                    ids_by_dir[cat_dir.name].add(item_id)
    return dates_by_id, ids_by_dir


def build_image_index(dataset_dir: Path, dates_by_id) -> dict:
    """Tạo dataset/image_index.csv (product_id, snapshot, image_file) từ repo index."""
    src = dataset_dir / "image" / "image_index.csv"
    dst = dataset_dir / "image_index.csv"
    out = {"rows": 0, "products": 0, "missing_files": 0, "no_dates": 0}
    if not src.exists():
        print("  [!] Không thấy image/image_index.csv -> bỏ qua")
        return out
    raw = read_csv(src)
    rows_out = []
    products_with_img = set()
    for r in raw:
        pid = (r.get("product_id") or "").strip()
        rel = (r.get("image_file") or "").strip().replace("\\", "/")
        if not pid or not rel:
            continue
        img_rel = "image/" + rel.lstrip("/")
        if not (dataset_dir / img_rel).exists():
            out["missing_files"] += 1
            continue
        dates = sorted(dates_by_id.get(pid, ()))
        if not dates:
            last_seen = (r.get("last_seen") or "").strip()
            if DATE_RE.match(last_seen):
                dates = [last_seen]
            else:
                out["no_dates"] += 1
                continue
        products_with_img.add(pid)
        for d in dates:
            rows_out.append({"product_id": pid, "snapshot": d, "image_file": img_rel})
    rows_out.sort(key=lambda x: (x["product_id"], x["snapshot"]))
    with open(dst, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["product_id", "snapshot", "image_file"])
        w.writeheader()
        w.writerows(rows_out)
    out["rows"] = len(rows_out)
    out["products"] = len(products_with_img)
    print(f"  [image_index] Đã tạo {dst.name}: {out['rows']} dòng cho {out['products']} sản phẩm "
          f"(thiếu file ảnh: {out['missing_files']}, không có ngày: {out['no_dates']})")
    return out


def diagnostics(dataset_dir: Path, dates_by_id, ids_by_dir):
    print("\n=== Chẩn đoán đồng bộ DATASET_MERGED (bản chuẩn của model AB5) vs keywords thô ===")
    merged_ids = {}
    for c in CATS:
        p = dataset_dir / "DATASET_MERGED" / c / "static_products.csv"
        if p.exists():
            merged_ids[c] = {r["id"].strip() for r in read_csv(p)}
    # id trùng giữa các category
    owner = defaultdict(list)
    for c, ids in merged_ids.items():
        for i in ids:
            owner[i].append(c)
    dup = {i: cs for i, cs in owner.items() if len(cs) > 1}
    if dup:
        from collections import Counter
        pairs = Counter(tuple(sorted(cs)) for cs in dup.values())
        print(f"  - DATASET_MERGED: {len(dup)} id nằm ở >1 category: {dict(pairs)}")
        print("    -> import_to_db.py sẽ ghi đè keyword_id/category của item theo thứ tự thư mục; "
              "nếu cần tách bạch, chỉnh cột static_products.csv rồi chạy lại sync.")
    # đối chiếu từng keyword thô
    norm = {"chuot-khong-day-a2ac": "chuot_khong_day", "sua-0e3e": "sua",
            "tai-nghe-khong-day-ab2d": "tai_nghe_khong_day"}
    for d in RAW_KEYWORD_DIRS:
        cat = norm[d]
        if cat not in merged_ids:
            continue
        raw_ids = ids_by_dir.get(d, set())
        miss = merged_ids[cat] - raw_ids
        extra = raw_ids - merged_ids[cat]
        print(f"  - keyword thô {d}: {len(raw_ids)} id | merged {cat}: {len(merged_ids[cat])} id | "
              f"thiếu so với merged: {len(miss)} | dư so với merged: {len(extra)}")
        if miss:
            print(f"      ví dụ id thiếu: {sorted(miss)[:5]}")
    if "ao_thun_nam" in merged_ids:
        print(f"  - ao_thun_nam: không có keyword thô -> đã sinh từ DATASET_MERGED ({len(merged_ids['ao_thun_nam'])} id)")
    kw_root = dataset_dir / "keywords"
    if kw_root.exists():
        dirs = sorted(p.name for p in kw_root.iterdir() if p.is_dir())
        print(f"  - Thư mục keywords/ sau sync: {dirs}")
        if any(d.startswith("laptop") for d in dirs):
            print("    -> laptop: model AB5 không hỗ trợ (HTTP 422 -> backend fallback heuristic); merged cũng không có laptop")
    # ảnh
    src = dataset_dir / "image" / "image_index.csv"
    if src.exists():
        raw = read_csv(src)
        from collections import Counter
        covered = {r["product_id"].strip() for r in raw}
        no_img = sorted(set(owner) - covered) if owner else []
        print(f"  - Ảnh: {len(raw)} dòng index cho {len(covered)} sản phẩm, category {dict(Counter(r.get('category') for r in raw))}")
        if owner:
            print(f"    -> {len(no_img)}/{len(owner)} sản phẩm không có ảnh (gồm toàn bộ áo thun nam vì T_shirt/ trống); "
                  "loader sẽ để image_path rỗng/URL nếu CSV có main_image_url")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Đồng bộ dataset Products -> cấu trúc import_to_db.py")
    ap.add_argument("--dataset-dir", default=str(DEFAULT_DATASET_DIR))
    args = ap.parse_args()
    dataset_dir = Path(args.dataset_dir)
    if not dataset_dir.exists():
        print(f"Không thấy {dataset_dir}. Chạy download_products.py trước.", file=sys.stderr)
        return 2

    print("=== 1. Sinh keyword ao_thun_nam từ DATASET_MERGED ===")
    synth_ao_thun(dataset_dir)

    print("=== 2. Quét snapshot theo sản phẩm & tạo image_index.csv ===")
    dates_by_id, ids_by_dir = scan_keyword_dates(dataset_dir)
    build_image_index(dataset_dir, dates_by_id)

    diagnostics(dataset_dir, dates_by_id, ids_by_dir)
    print("\nXong. Bước tiếp theo: chạy service/load_dataset/run.sh (hoặc import_to_db.py) trên server có PostgreSQL.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
