"""Nén ảnh và xuất database để deploy. Bỏ laptop vì web không hiển thị danh mục này.

Chạy từ thư mục gốc repo, khi container database local đang bật:
    python deploy/prepare_assets.py
Kết quả: dataset/deploy/images/*.webp và dataset/deploy/recsys.sql
"""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "dataset" / "image"
OUT = ROOT / "dataset" / "deploy"
DB = ["docker", "exec", "recsysweb-local-db-1"]
KEEP = "keyword_id <> 'laptop'"
# Đường dẫn máy local -> image/<tên file>.webp; frontend đọc phần sau "image/"
WEBP = r"regexp_replace(image_path, '^.*image/(.+)\.[^.]+$', 'image/\1.webp')"


def run(*args):
    return subprocess.run([*DB, *args], check=True, capture_output=True, encoding="utf-8").stdout


def psql(sql):
    return run("psql", "-U", "postgres", "-d", "recsys", "-At", "-c", sql)


def compress(name):
    """Trả về tên ảnh nếu file gốc hỏng, để web hiện "Chưa có ảnh"."""
    dst = (OUT / "images" / name).with_suffix(".webp")
    if dst.exists():
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(SRC / name) as im:
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGBA" if im.has_transparency_data else "RGB")
    except OSError:
        return name
    im.thumbnail((400, 400))
    tmp = dst.with_suffix(".tmp")
    im.save(tmp, "WEBP", quality=75)
    tmp.replace(dst)
    return None


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # console Windows mặc định cp1252
    paths = psql(f"SELECT DISTINCT image_path FROM items WHERE {KEEP} AND image_path LIKE '%image/%'").splitlines()
    names = [p.split("image/", 1)[1] for p in paths]
    with ThreadPoolExecutor() as pool:
        broken = [n for n in pool.map(compress, names) if n]
    print(f"{len(broken)} ảnh gốc hỏng hoặc thiếu")
    broken_sql = ", ".join(f"'{n}'" for n in broken) or "''"
    image_sql = f"CASE WHEN split_part(image_path, 'image/', 2) IN ({broken_sql}) THEN '' ELSE {WEBP} END"

    schema = run("pg_dump", "-U", "postgres", "-d", "recsys", "--schema-only", "--no-owner", "--no-privileges",
                 "--clean", "--if-exists", "-t", "keywords", "-t", "items", "-t", "snapshots")
    item_cols = "item_id, keyword_id, name, category, brand_id, seller_id, original_price, shop_name, image_path, imported_date"
    snap_cols = "item_id, snapshot_date, price, discount_rate, rating_average, review_count, sold_count"
    parts = [schema]
    for table, cols, query in [
        ("keywords", "keyword_id, display_name", f"SELECT keyword_id, display_name FROM keywords WHERE {KEEP}"),
        ("items", item_cols, f"SELECT {item_cols.replace('image_path', image_sql)} FROM items WHERE {KEEP}"),
        ("snapshots", snap_cols,
         f"SELECT {snap_cols} FROM snapshots WHERE item_id IN (SELECT item_id FROM items WHERE {KEEP})"),
    ]:
        parts.append(f"COPY public.{table} ({cols}) FROM stdin;\n{psql(f'COPY ({query}) TO STDOUT')}\\.\n")
    # Supabase mở schema public qua Data API; bật RLS để người ngoài không đọc/ghi được
    parts += [f"ALTER TABLE public.{t} ENABLE ROW LEVEL SECURITY;\n" for t in ("keywords", "items", "snapshots")]
    (OUT / "recsys.sql").write_text("\n".join(parts), encoding="utf-8", newline="\n")

    files = list((OUT / "images").rglob("*.webp"))
    print(f"{len(names) - len(broken)} ảnh cần, {len(files)} file, {sum(f.stat().st_size for f in files) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
