FROM python:3.12-slim

WORKDIR /app

# Alembic 加载 env.py 时需能 import app；与 uvicorn/python -m 共用项目根
ENV PYTHONPATH=/app

# 系统依赖（pymupdf 需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libmupdf-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

ARG INSTALL_PLAYWRIGHT=false
COPY requirements-screenshot.txt ./
RUN if [ "$INSTALL_PLAYWRIGHT" = "true" ]; then \
        pip install --timeout 1000 --retries 10 --progress-bar off -r requirements-screenshot.txt && \
        python -m playwright install --with-deps chromium; \
    fi

COPY . .

# 首次启动：执行数据库迁移 + 创建初始管理员，然后启动服务
CMD ["sh", "-c", "alembic upgrade head && python -m app.core.init_db && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
