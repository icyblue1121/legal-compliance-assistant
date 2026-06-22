# 法务合规审核助手 — 本地统一命令（路径相对于本 Makefile 所在仓库根目录）
.PHONY: test-backend test-frontend build-frontend test-all ci-local preflight preflight-fast dev dev-build dev-down prod-build prod-up rebuild-backend rebuild-frontend help

BACKEND_DIR  := $(CURDIR)/backend
FRONTEND_DIR := $(CURDIR)/frontend

# 与 README / CI 一致的测试库默认值（本地可覆盖：make test-backend TEST_DATABASE_URL=...）
TEST_DATABASE_URL ?= postgresql://compliance:test@127.0.0.1:54332/compliance_test
SECRET_KEY        ?= 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef

help:
	@echo "Targets:"
	@echo "  test-backend   - backend pytest（需 PostgreSQL + 环境变量）"
	@echo "  test-frontend  - frontend vitest"
	@echo "  build-frontend - frontend 生产构建"
	@echo "  test-all       - 后端测试 + 前端测试 + 前端构建"
	@echo "  ci-local       - 尽量按 GitHub Actions 顺序：装依赖、pytest、npm ci、test、build"
	@echo "  preflight      - 上线前检查：环境变量、DB、/api/health、pytest + 前端 test/build"
	@echo "  preflight-fast - 同上但跳过 pytest 与前端 test/build（仅快速门禁）"
	@echo "  dev            - Docker 本地热重载：前端 Vite + 后端 uvicorn --reload"
	@echo "  dev-build      - 预构建本地镜像并复用 BuildKit 下载缓存"
	@echo "  dev-down       - 停止本地热重载容器"
	@echo "  prod-build     - 构建生产镜像并启用 BuildKit 缓存"
	@echo "  prod-up        - 使用已构建镜像启动生产 compose，不强制重新构建"
	@echo "  rebuild-backend  - 仅重建后端镜像"
	@echo "  rebuild-frontend - 仅重建前端镜像"

test-backend:
	cd $(BACKEND_DIR) && \
		TEST_DATABASE_URL="$(TEST_DATABASE_URL)" SECRET_KEY="$(SECRET_KEY)" \
		python3 -m pytest -v --tb=short

test-frontend:
	cd $(FRONTEND_DIR) && npm run test

build-frontend:
	cd $(FRONTEND_DIR) && npm run build

test-all: test-backend test-frontend build-frontend

ci-local:
	cd $(BACKEND_DIR) && \
		python3 -m pip install --upgrade pip && \
		pip install -r requirements.txt -r requirements-dev.txt && \
		TEST_DATABASE_URL="$(TEST_DATABASE_URL)" SECRET_KEY="$(SECRET_KEY)" \
		python3 -m pytest -v --tb=short
	cd $(FRONTEND_DIR) && npm ci && npm run test && npm run build

preflight:
	cd $(CURDIR) && \
		TEST_DATABASE_URL="$(TEST_DATABASE_URL)" SECRET_KEY="$(SECRET_KEY)" \
		python3 scripts/preflight.py

preflight-fast:
	cd $(CURDIR) && \
		TEST_DATABASE_URL="$(TEST_DATABASE_URL)" SECRET_KEY="$(SECRET_KEY)" \
		python3 scripts/preflight.py --fast

dev:
	cd $(CURDIR) && docker compose -f docker-compose.yml -f docker-compose.dev.yml up db backend frontend-dev

dev-build:
	cd $(CURDIR) && DOCKER_BUILDKIT=1 docker compose build

dev-down:
	cd $(CURDIR) && docker compose -f docker-compose.yml -f docker-compose.dev.yml down

prod-build:
	cd $(CURDIR) && DOCKER_BUILDKIT=1 COMPOSE_DOCKER_CLI_BUILD=1 docker compose build

prod-up:
	cd $(CURDIR) && docker compose up -d

rebuild-backend:
	cd $(CURDIR) && DOCKER_BUILDKIT=1 COMPOSE_DOCKER_CLI_BUILD=1 docker compose build backend

rebuild-frontend:
	cd $(CURDIR) && DOCKER_BUILDKIT=1 COMPOSE_DOCKER_CLI_BUILD=1 docker compose build frontend
