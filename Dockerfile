# Pha 1: Builder (Chứa các công cụ biên dịch và uv)
FROM python:3.11-slim AS builder

# Tải uv siêu tốc từ ảnh chính thức của astral-sh
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Đặt thư mục làm việc
WORKDIR /app

# Copy lockfile và file mô tả package (Để tận dụng cache Docker layer)
COPY pyproject.toml uv.lock ./

# Cài đặt tất cả dependencies vào thư mục ảo cục bộ (.venv) theo lockfile
# Flag --no-dev giúp lược bỏ các package kiểm thử (pytest, ruff...)
# Flag --no-install-project giúp chỉ cài thư viện, không cài source code ứng dụng
RUN uv sync --frozen --no-dev --no-install-project


# Pha 2: Runner (Chỉ chứa môi trường Python thuần và code dự án - cực nhẹ)
FROM python:3.11-slim AS runner

# Đặt biến môi trường Python tối ưu
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    # Kích hoạt sẵn môi trường ảo vừa copy từ pha 1
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# (Tuỳ chọn) Cài các thư viện hệ thống cần thiết khi chạy (VD: Nếu bạn dùng Postgres)
# RUN apt-get update && apt-get install -y --no-install-recommends libpq-dev && rm -rf /var/lib/apt/lists/*

# Copy TRỌN BỘ môi trường ảo đã được build/tối ưu từ pha Builder sang
COPY --from=builder /app/.venv /app/.venv

# Bây giờ mới copy mã nguồn dự án của bạn (thường xuyên thay đổi nên để cuối cùng)
COPY agent/ ./agent/

# Expose cổng cho Dashboard nếu có bật
EXPOSE 8000

# Khởi chạy agent trực tiếp (Bởi vì PATH đã trỏ tới /app/.venv/bin nên lệnh python này lấy từ venv)
CMD ["python", "-m", "agent"]
