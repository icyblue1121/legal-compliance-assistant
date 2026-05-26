FROM python:3.12-slim

WORKDIR /app

# Alembic 加载 env.py 时需能 import app；与 uvicorn/python -m 共用项目根
ENV PYTHONPATH=/app

# 系统依赖（pymupdf 需要）
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    sed -i 's/deb.debian.org/mirrors.ustc.edu.cn/g' /etc/apt/sources.list.d/debian.sources && \
    apt-get -o Acquire::Retries=10 update && \
    apt-get -o Acquire::Retries=10 install -y --no-install-recommends \
    libmupdf-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -i https://mirrors.aliyun.com/pypi/simple/ \
        --trusted-host mirrors.aliyun.com \
        --retries 10 --timeout 120 \
        -r requirements.txt

ARG INSTALL_PLAYWRIGHT=false
COPY requirements-screenshot.txt ./
# Browser binaries must NOT use a BuildKit cache mount — cache mounts are
# discarded after the build step and the binaries would be absent at runtime.
RUN --mount=type=cache,target=/root/.cache/pip \
    --mount=type=cache,target=/var/cache/apt \
    --mount=type=cache,target=/var/lib/apt/lists \
    if [ "$INSTALL_PLAYWRIGHT" = "true" ]; then \
        export DEBIAN_FRONTEND=noninteractive; \
        apt-get -o Acquire::Retries=10 update && apt-get -o Acquire::Retries=10 install -y --no-install-recommends --fix-missing \
            ca-certificates \
            fonts-liberation \
            fonts-noto-color-emoji \
            fonts-unifont \
            libasound2t64 \
            libatk-bridge2.0-0t64 \
            libatk1.0-0t64 \
            libatspi2.0-0t64 \
            libcups2t64 \
            libdbus-1-3 \
            libdrm2 \
            libgbm1 \
            libgtk-3-0t64 \
            libnspr4 \
            libnss3 \
            libx11-6 \
            libx11-xcb1 \
            libxcb1 \
            libxcomposite1 \
            libxdamage1 \
            libxext6 \
            libxfixes3 \
            libxkbcommon0 \
            libxrandr2 \
            libxshmfence1 \
            xdg-utils \
        && rm -rf /var/lib/apt/lists/* && \
        pip install -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com \
            --timeout 1000 --retries 10 --progress-bar off -r requirements-screenshot.txt && \
        python -m playwright install chromium; \
    fi

COPY . .

# 首次启动：执行数据库迁移 + 创建初始管理员，然后启动服务
CMD ["sh", "-c", "alembic upgrade head && python -m app.core.init_db && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
