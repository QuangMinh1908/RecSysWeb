#!/usr/bin/env bash
# =============================================================================
# setup_server.sh - Cài đặt toàn bộ môi trường "server gốc" cho RecSysWeb trên
# máy ảo Ubuntu (user ds300), chạy 1 lần sau khi đã chép project + dataset vào
# /home/ds300/Demo-Web
#
# Cách dùng (trong VM Ubuntu, đăng nhập bằng user ds300):
#   cd /home/ds300/Demo-Web
#   chmod +x service/setup_server.sh && ./service/setup_server.sh
#
# Có thể bỏ qua từng bước bằng biến môi trường (1 = bỏ qua):
#   SKIP_APT=1  SKIP_DB=1  SKIP_ENV=1  SKIP_IMPORT=1  SKIP_BUILD=1  SKIP_FRONTEND=1
# =============================================================================
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-/home/ds300/Demo-Web}"
CONDA_DIR="${CONDA_DIR:-$HOME/miniconda3}"
ENV_NAME="${ENV_NAME:-recsys}"
PY="$CONDA_DIR/envs/$ENV_NAME/bin/python"
DB_NAME="${DB_NAME:-recsys}"
DB_USER="${DB_USER:-postgres}"
DB_PASSWORD="${DB_PASSWORD:-123456}"   # khớp 2-core-backend/.../application.yml

log()  { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
ok()   { printf '    [OK] %s\n' "$*"; }
die()  { printf '\n[LOI] %s\n' "$*" >&2; exit 1; }

# -----------------------------------------------------------------------------
# 0. Kiểm tra cơ bản
# -----------------------------------------------------------------------------
[ "$(id -u)" -ne 0 ] || die "Đừng chạy bằng root/sudo. Hãy chạy với user ds300: ./service/setup_server.sh"
[ -f "$PROJECT_DIR/start-all.sh" ] || die "Không thấy project tại $PROJECT_DIR (thiếu start-all.sh)."
[ -f "$PROJECT_DIR/service/load_dataset/schema.sql" ] || die "Thiếu service/load_dataset/schema.sql"
[ -f "$PROJECT_DIR/service/load_dataset/import_to_db.py" ] || die "Thiếu service/load_dataset/import_to_db.py"

# File/ thư mục giải nén từ zip tạo trên Windows có thể mang quyền chỉ đọc
# (dr-xr-xr-x) -> không tạo được __pycache__, target/, node_modules/, data/image, *.log.
# Mở quyền ghi cho owner trên toàn bộ project để các bước sau chạy được.
chmod -R u+rwX "$PROJECT_DIR" 2>/dev/null || true

log "0/7 Kiểm tra quyền sudo (có thể hỏi mật khẩu của user ds300)"
sudo -v
ok "Project: $PROJECT_DIR"

# -----------------------------------------------------------------------------
# 1. Cài gói hệ thống: PostgreSQL, JDK 21, Maven, Node.js, công cụ
# -----------------------------------------------------------------------------
if [ "${SKIP_APT:-0}" != "1" ]; then
    log "1/7 Cài gói hệ thống (PostgreSQL, JDK 21, Maven, Node.js, npm...)"
    sudo DEBIAN_FRONTEND=noninteractive apt-get update -y
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates curl wget git build-essential unzip \
        postgresql postgresql-contrib maven nodejs npm
    if apt-cache show openjdk-21-jdk 2>/dev/null | grep -q '^Package: openjdk-21-jdk$'; then
        sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends openjdk-21-jdk
    else
        echo "    [!] Không có gói openjdk-21-jdk trong apt, cài default-jdk"
        sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends default-jdk
    fi
    # Nếu có JDK 21 theo đường dẫn chuẩn thì đặt làm mặc định cho java/javac/maven
    for cand in /usr/lib/jvm/java-21-openjdk-amd64 /usr/lib/jvm/java-21-openjdk; do
        if [ -x "$cand/bin/javac" ]; then
            sudo update-alternatives --set java "$cand/bin/java"  2>/dev/null || true
            sudo update-alternatives --set javac "$cand/bin/javac" 2>/dev/null || true
            break
        fi
    done
    ok "java: $(java -version 2>&1 | head -n 1)"
    ok "javac: $(javac -version 2>&1 | head -n 1)"
    ok "maven: $(mvn -version 2>&1 | head -n 1)"
    ok "node: $(node --version) | npm: $(npm --version)"
else
    log "1/7 Bỏ qua cài gói hệ thống (SKIP_APT=1)"
fi

# -----------------------------------------------------------------------------
# 2. PostgreSQL: bật service, đặt mật khẩu postgres=123456, tạo DB recsys + schema
# -----------------------------------------------------------------------------
if [ "${SKIP_DB:-0}" != "1" ]; then
    log "2/7 Cấu hình PostgreSQL (DB $DB_NAME, user $DB_USER)"
    sudo systemctl enable --now postgresql
    sudo -u postgres psql -v ON_ERROR_STOP=1 -q -c "ALTER USER $DB_USER WITH PASSWORD '$DB_PASSWORD';"
    if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1; then
        sudo -u postgres createdb -O "$DB_USER" "$DB_NAME"
        ok "Đã tạo database $DB_NAME"
    else
        ok "Database $DB_NAME đã tồn tại"
    fi
    sudo -u postgres psql -v ON_ERROR_STOP=1 -q -d "$DB_NAME" < "$PROJECT_DIR/service/load_dataset/schema.sql"
    ok "Đã tạo/cập nhật 4 bảng: keywords, items, snapshots, image_index"
else
    log "2/7 Bỏ qua cấu hình PostgreSQL (SKIP_DB=1)"
fi

# -----------------------------------------------------------------------------
# 3. Conda env `recsys` tại /home/ds300/miniconda3 (đúng đường dẫn các .sh hardcode)
# -----------------------------------------------------------------------------
if [ "${SKIP_ENV:-0}" != "1" ]; then
    log "3/7 Cài Miniforge + conda env '$ENV_NAME' tại $CONDA_DIR"
    if [ ! -x "$CONDA_DIR/bin/conda" ]; then
        installer="$(mktemp /tmp/miniforge.XXXXXX.sh)"
        curl -fL --retry 3 --retry-delay 3 \
            -o "$installer" \
            "https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh"
        bash "$installer" -b -p "$CONDA_DIR"
        rm -f "$installer"
        ok "Đã cài Miniforge vào $CONDA_DIR"
    else
        ok "Đã có conda tại $CONDA_DIR"
    fi
    if [ ! -x "$PY" ]; then
        "$CONDA_DIR/bin/conda" create -y -n "$ENV_NAME" python=3.12
    fi
    "$PY" -m pip install --quiet --upgrade pip
    "$PY" -m pip install --quiet -r "$PROJECT_DIR/3-model-service/requirements.txt" psycopg2-binary
    ok "Python env: $("$PY" --version) | $(ls "$CONDA_DIR/envs/$ENV_NAME/bin/uvicorn" 2>/dev/null || true)"
else
    log "3/7 Bỏ qua cài conda env (SKIP_ENV=1)"
fi

# -----------------------------------------------------------------------------
# 4. Import dataset vào PostgreSQL (tạo symlink data/image -> dataset/image)
# -----------------------------------------------------------------------------
if [ "${SKIP_IMPORT:-0}" != "1" ]; then
    log "4/7 Import dataset vào PostgreSQL"
    [ -f "$PROJECT_DIR/dataset/image_index.csv" ] || die "Thiếu dataset/image_index.csv — hãy chép thư mục dataset/ vào $PROJECT_DIR/dataset trước."
    [ -d "$PROJECT_DIR/dataset/keywords" ] || die "Thiếu dataset/keywords/ — hãy chép thư mục dataset/ vào $PROJECT_DIR/dataset trước."
    "$PY" "$PROJECT_DIR/service/load_dataset/import_to_db.py" \
        --db-host localhost --db-port 5432 --db-name "$DB_NAME" \
        --db-user "$DB_USER" --db-password "$DB_PASSWORD"
else
    log "4/7 Bỏ qua import dataset (SKIP_IMPORT=1)"
fi

# -----------------------------------------------------------------------------
# 5. Build backend Spring Boot -> target/core-backend-0.0.1-SNAPSHOT.jar
# -----------------------------------------------------------------------------
if [ "${SKIP_BUILD:-0}" != "1" ]; then
    log "5/7 Build backend (mvn package, lần đầu tải khá nhiều dependency)"
    # Maven phải dùng JDK >= 21 (pom.xml đặt <java.version>21</java.version>)
    JDK_HOME="${JAVA_HOME:-}"
    for cand in /usr/lib/jvm/java-21-openjdk-amd64 /usr/lib/jvm/java-21-openjdk \
                /usr/lib/jvm/temurin-21-jdk-amd64; do
        if [ -x "$cand/bin/javac" ]; then JDK_HOME="$cand"; break; fi
    done
    if [ -n "$JDK_HOME" ] && [ -x "$JDK_HOME/bin/javac" ]; then
        echo "    Dùng JDK: $("$JDK_HOME/bin/javac" -version 2>&1)"
    else
        echo "    [!] Không tìm thấy JDK 21 — Maven sẽ dùng javac mặc định ($(javac -version 2>&1))."
        echo "        Nếu lỗi 'release version 21 not supported', cài openjdk-21-jdk rồi chạy lại với SKIP_*=1."
    fi
    JAVA_HOME_BUILD="${JDK_HOME:-${JAVA_HOME:-}}"
    (cd "$PROJECT_DIR/2-core-backend" && \
        JAVA_HOME="$JAVA_HOME_BUILD" PATH="${JAVA_HOME_BUILD:+$JAVA_HOME_BUILD/bin:}$PATH" \
        mvn -B -ntp -q -DskipTests package)
    JAR="$PROJECT_DIR/2-core-backend/target/core-backend-0.0.1-SNAPSHOT.jar"
    [ -f "$JAR" ] || die "Build backend không tạo ra $JAR"
    ok "Đã tạo $JAR ($(du -h "$JAR" | cut -f1))"
else
    log "5/7 Bỏ qua build backend (SKIP_BUILD=1)"
fi

# -----------------------------------------------------------------------------
# 6. Cài dependency frontend (node_modules)
# -----------------------------------------------------------------------------
if [ "${SKIP_FRONTEND:-0}" != "1" ]; then
    log "6/7 Cài npm dependencies cho frontend"
    (cd "$PROJECT_DIR/1-frontend-web" && npm install --no-audit --no-fund)
    ok "node_modules: $(du -sh "$PROJECT_DIR/1-frontend-web/node_modules" 2>/dev/null | cut -f1)"
else
    log "6/7 Bỏ qua npm install (SKIP_FRONTEND=1)"
fi

# -----------------------------------------------------------------------------
# 7. Quyền thực thi + kiểm tra nhanh dữ liệu trong DB
# -----------------------------------------------------------------------------
log "7/7 Cấp quyền thực thi cho các script .sh và kiểm tra dữ liệu DB"
chmod +x "$PROJECT_DIR"/*.sh "$PROJECT_DIR"/3-model-service/*.sh "$PROJECT_DIR"/service/load_dataset/*.sh 2>/dev/null || true

sudo -u postgres psql -d "$DB_NAME" -P pager=off -c \
    "SELECT keyword_id, count(*) AS items FROM items GROUP BY 1 ORDER BY 1;" || true
sudo -u postgres psql -d "$DB_NAME" -P pager=off -tAc \
    "SELECT count(*) FROM items; " | sed 's/^/    tong items: /' || true
sudo -u postgres psql -d "$DB_NAME" -P pager=off -tAc \
    "SELECT count(*) FROM snapshots; " | sed 's/^/    tong snapshots: /' || true
sudo -u postgres psql -d "$DB_NAME" -P pager=off -tAc \
    "SELECT count(*) FROM image_index; " | sed 's/^/    tong image_index: /' || true

cat <<EOF

===============================================================================
  XONG! Môi trường server đã sẵn sàng.
  Khởi động tất cả dịch vụ:
      cd $PROJECT_DIR && ./start-all.sh
  Kiểm tra trạng thái:
      cd $PROJECT_DIR && ./status.sh
  Log khi có lỗi:
      tail -n 50 $PROJECT_DIR/model.log $PROJECT_DIR/backend.log $PROJECT_DIR/frontend.log
  Dừng tất cả:
      cd $PROJECT_DIR && ./stop-all.sh
===============================================================================
EOF
