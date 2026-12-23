"""Tải dataset/deploy/images lên bucket public "images" của Supabase. Chạy lại được nếu đứt mạng.

    python deploy/upload_images.py https://<project-ref>.supabase.co
Script hỏi secret key (sb_secret_...) khi chạy; key không hiện ra và không được lưu.
"""
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
from pathlib import Path
from urllib.parse import quote

IMAGES = Path(__file__).resolve().parent.parent / "dataset" / "deploy" / "images"


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # console Windows mặc định cp1252
    base = sys.argv[1].rstrip("/")
    key = getpass("Supabase secret key: ").strip()

    def upload(path):
        url = f"{base}/storage/v1/object/images/{quote(path.relative_to(IMAGES).as_posix())}"
        headers = {"apikey": key, "Content-Type": "image/webp", "Cache-Control": "max-age=604800", "x-upsert": "true"}
        error = None
        for _ in range(3):
            try:
                urllib.request.urlopen(urllib.request.Request(url, path.read_bytes(), headers), timeout=30).close()
                return None
            except urllib.error.HTTPError as e:
                error = f"{path.name}: HTTP {e.code} {e.read()[:200]!r}"
            except OSError as e:
                error = f"{path.name}: {e}"
        return error

    files = sorted(IMAGES.rglob("*.webp"))
    first = upload(files[0])
    if first:
        sys.exit(f"Dừng, ảnh đầu tiên lỗi: {first}")
    with ThreadPoolExecutor(8) as pool:
        errors = [e for e in pool.map(upload, files[1:]) if e]
    print(f"Xong {len(files) - len(errors)}/{len(files)} ảnh")
    if errors:
        sys.exit("\n".join(errors[:10]))


if __name__ == "__main__":
    main()
