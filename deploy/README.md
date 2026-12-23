# Deploy miễn phí: Supabase + Render + Vercel

Làm đúng thứ tự dưới đây. Mật khẩu và secret key chỉ nhập vào terminal hoặc trang của dịch vụ, không đưa vào Git hay chat.

Chạy lệnh ở thư mục gốc repo, bằng PowerShell.

## 1. Tạo ảnh nén và file database

Bật database local trước.

```powershell
pip install pillow
python deploy/prepare_assets.py
```

Kết quả nằm trong `dataset/deploy/` (Git bỏ qua thư mục này).

## 2. Supabase: database và ảnh

1. Tạo project mới, region **Singapore**. Lưu lại mật khẩu database.
2. Bấm **Connect**, chọn **Session pooler** (cổng 5432). Ghi lại host và user dạng `postgres.<project-ref>`. Không dùng Direct connection vì gói free chỉ có IPv6.
3. Nạp database. Lệnh sẽ hỏi mật khẩu. File SQL xóa và tạo lại 3 bảng `keywords`, `items`, `snapshots`, nên chỉ chạy trên project dành riêng cho web này.

   ```powershell
   docker run -it --rm -v "${PWD}/dataset/deploy:/d" postgres:16-alpine psql "host=<POOLER_HOST> port=5432 user=postgres.<PROJECT_REF> dbname=postgres sslmode=require" -v ON_ERROR_STOP=1 -1 -f /d/recsys.sql
   ```

4. Vào **Storage**, tạo bucket tên `images`, bật **Public bucket**.
5. Vào **Settings > API Keys**, lấy secret key (`sb_secret_...`), rồi tải ảnh lên. Script sẽ hỏi key.

   ```powershell
   python deploy/upload_images.py https://<PROJECT_REF>.supabase.co
   ```

## 3. Render: model và backend

1. Chọn **New > Blueprint**, trỏ tới repo này. Render đọc `render.yaml` và hỏi các giá trị sau:

   | Biến | Giá trị |
   |---|---|
   | `SPRING_DATASOURCE_URL` | `jdbc:postgresql://<POOLER_HOST>:5432/postgres?sslmode=require` |
   | `SPRING_DATASOURCE_USERNAME` | `postgres.<PROJECT_REF>` |
   | `SPRING_DATASOURCE_PASSWORD` | mật khẩu database |
   | `APP_MODEL_URL` | `https://recsys-model.onrender.com` |
   | `APP_CORS_ALLOWED_ORIGINS` | `http://localhost:5173` (sửa lại ở bước 5) |

2. Render có thể thêm hậu tố vào địa chỉ nếu tên đã có người dùng. Xem địa chỉ thật của `recsys-model` và sửa `APP_MODEL_URL` nếu khác.
3. Mở `https://<địa chỉ model>/health` và `https://<địa chỉ backend>/meta/keywords` để kiểm tra.

## 4. Vercel: web

Import repo, đặt **Root Directory** là `1-frontend-web`, thêm 2 biến môi trường rồi deploy:

| Biến | Giá trị |
|---|---|
| `VITE_API_URL` | địa chỉ backend trên Render, không có `/` ở cuối |
| `VITE_IMAGE_URL` | `https://<PROJECT_REF>.supabase.co/storage/v1/object/public/images` |

Hai biến này được ghi vào lúc build, nên đổi giá trị thì phải deploy lại.

## 5. Nối web với backend

Trên Render, đổi `APP_CORS_ALLOWED_ORIGINS` thành địa chỉ Vercel chính thức, không có `/` ở cuối.

## 6. Giữ web không ngủ

Render cho service ngủ sau 15 phút không có truy cập. Dùng một dịch vụ cron (ví dụ cron-job.org) gọi hai địa chỉ sau mỗi 10 phút:

- `https://<địa chỉ model>/health`
- `https://<địa chỉ backend>/meta/keywords`

Hai service chạy liên tục 7 ngày dùng khoảng 336 giờ, trong mức 750 giờ miễn phí mỗi tháng. Tắt cron sau buổi bảo vệ.

## 7. Kiểm tra

Mở web trên điện thoại dùng 4G, tìm cả 4 danh mục. Nhãn phải là "Xếp hạng bởi AI · AB5_lightgbm". Nếu hiện "Xếp hạng theo quy tắc" thì backend chưa gọi được model: xem lại `APP_MODEL_URL` và log của backend.
