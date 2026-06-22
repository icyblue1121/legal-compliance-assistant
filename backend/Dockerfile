FROM python:3.12-slim

WORKDIR /app

# Alembic 加载 env.py 时需能 import app；与 uvicorn/python -m 共用项目根
ENV PYTHONPATH=/app

# 系统依赖（pymupdf 需要）
# 使用清华镜像，比 USTC 对 Docker Desktop 环境更稳定
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list.d/debian.sources && \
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

# Playwright step 1/3 — system libraries for headless Chromium.
# GTK (libgtk-3-0t64) is intentionally omitted: headless Chromium with
# --no-sandbox does not need it, and its transitive closure pulls in
# ~80 MB of extra packages that can exhaust Docker build memory.
# Each step is a separate layer so Docker can cache partial progress.
# The outer retry loop handles transient mirror EOF errors.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    if [ "$INSTALL_PLAYWRIGHT" = "true" ]; then \
        export DEBIAN_FRONTEND=noninteractive; \
        n=0; \
        until apt-get -o Acquire::Retries=15 -o Acquire::ForceIPv4=true update \
              && apt-get -o Acquire::Retries=15 -o Acquire::ForceIPv4=true \
                  install -y --no-install-recommends --fix-missing \
                  ca-certificates \
                  fonts-liberation \
                  libasound2t64 \
                  libatk-bridge2.0-0t64 \
                  libatk1.0-0t64 \
                  libatspi2.0-0t64 \
                  libcups2t64 \
                  libdbus-1-3 \
                  libdrm2 \
                  libgbm1 \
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
                  libxrandr2; \
              do \
              n=$((n+1)); [ $n -ge 5 ] && exit 1; echo "apt retry $n/5, waiting 10s..."; sleep 10; \
        done; \
        rm -rf /var/lib/apt/lists/*; \
    fi

# Playwright step 2/3 — install the Python package.
RUN --mount=type=cache,target=/root/.cache/pip \
    if [ "$INSTALL_PLAYWRIGHT" = "true" ]; then \
        pip install -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com \
            --timeout 1000 --retries 10 --progress-bar off -r requirements-screenshot.txt; \
    fi

# Playwright step 3/3 — download Chromium browser binary.
# NO cache mount here: BuildKit cache mounts are discarded after the build
# step, so the binary would be absent at container runtime if cached.
RUN if [ "$INSTALL_PLAYWRIGHT" = "true" ]; then \
        python -m playwright install chromium; \
    fi

COPY . .

# 首次启动：执行数据库迁移 + 创建初始管理员，然后启动服务
CMD ["sh", "-c", "alembic upgrade head && python -m app.core.init_db && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
