-- =============================================================================
-- Schema PostgreSQL cho RecSysWeb (database: recsys)
-- Tái dựng từ đúng các câu lệnh trong:
--   service/load_dataset/import_to_db.py
--   2-core-backend/.../repository/ItemQueryRepository.java
--   2-core-backend/.../repository/MetaRepository.java
-- (repo gốc không kèm thư mục database/init; backend đặt spring.jpa.hibernate.ddl-auto=none
--  nên phải tạo 4 bảng này trước khi chạy import_to_db.py)
--
-- Chạy:  psql -h localhost -U postgres -d recsys -f service/load_dataset/schema.sql
-- =============================================================================

CREATE TABLE IF NOT EXISTS keywords (
    keyword_id   VARCHAR(64)  PRIMARY KEY,
    display_name VARCHAR(255) NOT NULL
);

-- Mỗi sản phẩm có 1 dòng cho mỗi ngày nó xuất hiện (imported_date = ngày snapshot)
CREATE TABLE IF NOT EXISTS items (
    item_id        BIGINT       NOT NULL,
    imported_date  DATE         NOT NULL,
    keyword_id     VARCHAR(64)  NOT NULL REFERENCES keywords (keyword_id),
    name           TEXT         NOT NULL,
    category       VARCHAR(64)  NOT NULL,
    brand_id       BIGINT       NOT NULL DEFAULT 0,
    seller_id      BIGINT       NOT NULL DEFAULT 0,
    original_price DOUBLE PRECISION NOT NULL DEFAULT 0,
    shop_name      TEXT,
    image_path     TEXT,
    PRIMARY KEY (item_id, imported_date)
);

CREATE INDEX IF NOT EXISTS idx_items_keyword_date ON items (keyword_id, imported_date);

CREATE TABLE IF NOT EXISTS snapshots (
    item_id        BIGINT       NOT NULL,
    snapshot_date  DATE         NOT NULL,
    price          DOUBLE PRECISION,
    discount_rate  DOUBLE PRECISION,
    rating_average DOUBLE PRECISION,
    review_count   INTEGER,
    sold_count     DOUBLE PRECISION,
    PRIMARY KEY (item_id, snapshot_date)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_item_date ON snapshots (item_id, snapshot_date);

-- Ảnh theo (sản phẩm, ngày); file_path là đường dẫn tuyệt đối lúc chạy import_to_db.py
CREATE TABLE IF NOT EXISTS image_index (
    item_id    BIGINT NOT NULL,
    image_date DATE   NOT NULL,
    file_path  TEXT   NOT NULL,
    PRIMARY KEY (item_id, image_date)
);
