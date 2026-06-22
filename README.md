# 法务合规审核助手

## 本地 Makefile 命令

仓库根目录提供统一入口（需已安装 `make`、`python3`、`Node 20+`；后端测试需本机可连的 PostgreSQL 测试库）：

| 目标 | 说明 |
|------|------|
| `make help` | 列出目标说明 |
| `make test-backend` | `backend` 目录执行 `pytest`（默认 `TEST_DATABASE_URL` 指向 `127.0.0.1:54332`，可用变量覆盖） |
| `make test-frontend` | `npm run test`（Vitest） |
| `make build-frontend` | `npm run build` |
| `make test-all` | 依次：`test-backend`、`test-frontend`、`build-frontend` |
| `make ci-local` | 模拟 CI：`pip install` + `pytest`，再 `npm ci` + `test` + `build` |
| `make preflight` | 运行 `scripts/preflight.py`：环境变量、DB `SELECT 1`、`/api/health`、后端 pytest + 前端 test/build（见下文） |
| `make preflight-fast` | 同上，但跳过 pytest 与前端 test/build，适合 CI 前快速自检 |

示例：

```bash
make test-frontend build-frontend
make test-backend TEST_DATABASE_URL=postgresql://compliance:test@127.0.0.1:5432/compliance_test
```

---

## 部署前检查（Preflight）

### 一键脚本（推荐）

仓库根目录：

```bash
# 完整检查（需本机 PostgreSQL 可连、已安装 backend/frontend 依赖）
export TEST_DATABASE_URL=postgresql://compliance:test@127.0.0.1:54332/compliance_test
export SECRET_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
# 生产库探活可额外 export DATABASE_URL=...（与 .env 二选一；脚本会优先用 DATABASE_URL）
make preflight
```

快速模式（只做环境变量 + DB + 健康检查，不跑 pytest / 前端构建）：

```bash
make preflight-fast
```

直接调用 Python（与 `make` 等价，便于传参）：

```bash
TEST_DATABASE_URL=... SECRET_KEY=... python3 scripts/preflight.py --help
python3 scripts/preflight.py --skip-health              # 未启动 API 时不请求 /api/health
python3 scripts/preflight.py --skip-backend-test        # 仅跳过 pytest
python3 scripts/preflight.py --skip-frontend-build      # 仅跳过 vite build
```

行为说明：

- **FAIL（退出码 1）**：`DATABASE_URL` 与 `TEST_DATABASE_URL` 均未设置、`SECRET_KEY` 未设置、数据库 `SELECT 1` 失败、pytest / `npm test` / `npm run build` 失败等。
- **WARN（仍退出 0）**：`OPENAI_*` / `LLM_*` / `PUBLIC_ADMIN_BASE_URL` 等提示类项；**后端未启动**时访问 `/api/health` 会 WARN（不会当作崩溃）。
- 健康检查 URL 默认 `http://127.0.0.1:8000/api/health`，可用环境变量 `PREFLIGHT_HEALTH_URL` 覆盖。

常见失败：

| 现象 | 处理 |
|------|------|
| `database:SELECT 1` FAIL | 确认 Postgres 已启动、`TEST_DATABASE_URL`/`DATABASE_URL` 主机端口与账号正确 |
| `backend:pytest` FAIL | 先 `pip install -r backend/requirements.txt -r backend/requirements-dev.txt`；测试库需与 `TEST_DATABASE_URL` 一致 |
| `frontend:npm *` FAIL | 在 `frontend/` 执行 `npm ci` 后再跑 `make preflight` |
| `env:SECRET_KEY` FAIL | 导出 64 位 hex，与 README 测试说明一致 |

手工清单（与脚本互补）：

上线或交付演示环境前建议逐项确认：

1. **环境变量**：从 `.env.example` 复制为 `.env`，填写 `DATABASE_URL`、`SECRET_KEY`（64 位 hex）、`DB_*`、`ADMIN_USERNAME` / `ADMIN_PASSWORD`、`UPLOAD_DIR`、`CHROMA_PERSIST_DIR`；按需填写或随后在后台配置 LLM/Embedding。若启用告警邮件，请设置 `PUBLIC_ADMIN_BASE_URL` 为管理端对外可访问根 URL（无尾斜杠），否则邮件内「查看详情」默认指向 `http://127.0.0.1:5173`（仅便于本地联调）。
2. **数据库**：PostgreSQL 可连；容器启动时后端会执行 `alembic upgrade head`（见 `backend/Dockerfile`）。确认 `docker compose` 中 `db` 健康检查通过后再依赖 `backend`。
3. **管理员初始化**：首次启动运行 `python -m app.core.init_db`（已包含在镜像 CMD），仅当库中无管理员时根据 `ADMIN_*` 创建超级管理员；之后应在后台修改默认密码。
4. **附件安全**：上传文件仅存服务器路径，下载走鉴权 API（路径限制在 `UPLOAD_DIR` 下）。部署时勿将上传目录以静态文件 URL 直接对外暴露。
5. **LLM / Embedding 连通性**：在后台配置 API Key 与模型后，调用 `GET /api/health`，确认 `llm`、`embedding` 为 `ok` 或为预期的 `not_configured`（未配置时审核会失败或降级，依实现而定）。
6. **网页视觉审核**：网页审核会从 HTML 中筛选多张主视觉、宣传海报、Banner、轮播图或图像化文字候选送入 Vision；如需补充浏览器渲染后的页面上下文，先构建后端依赖基础镜像（见下方命令），再设置 `WEBPAGE_SCREENSHOT_AUDIT=true`，系统会发送渲染后可见文字、首屏和若干页面切片截图，并保留包含备案/健康游戏忠告等信息的页尾合规截图。
7. **CI 通过条件**：与 `.github/workflows/ci.yml` 一致 — 后端需 `TEST_DATABASE_URL` + `SECRET_KEY` 且 `pytest` 全绿；前端需 `npm ci`、`npm run test`、`npm run build` 成功。

PRD 与实现对照见 [docs/PRD-CHECKLIST.md](docs/PRD-CHECKLIST.md)。

---

## 已知风险与限制

| 类别 | 说明 |
|------|------|
| 外部依赖 | 审核与索引依赖第三方 LLM/Embedding；网络、配额、模型变更均可能导致失败；健康检查仅作探活，不保证业务语义正确。 |
| 告警邮件 | 需正确配置 SMTP 与 `ALERT_ENABLED`；`PUBLIC_ADMIN_BASE_URL`（或后台同名系统配置）决定邮件中「查看详情」链接；未配置时回退 `http://127.0.0.1:5173`。 |
| 实时性 | 高风险角标依赖页面加载/刷新，非推送实时更新。 |
| 备份 | Compose 将 `./backup` 挂载到数据库容器，**不自动执行**每日 `pg_dump`；需自行 cron 或运维流程。 |
| 日志 | 结构化 JSON 日志与 30 天保留策略见 PRD，当前实现以常规应用日志为主，生产请叠加采集与轮转策略。 |
| 多图视觉审核 | 上传图片、网页抓取到的多张主视觉/轮播/海报图片，以及可选网页截图切片会一起进入多模态审核；开启网页截图审核时，还会提取浏览器渲染后的可见文字，补充 SPA 页面底部备案/健康游戏忠告等动态渲染内容。若模型不支持 Vision，会降级为纯文本审核并在记录中标明图片未被视觉读取。 |
| 网页截图 | 截图审核依赖 Playwright/Chromium，默认关闭；开启前需构建带 `INSTALL_PLAYWRIGHT=true` 的后端依赖基础镜像，开启后会增加审核耗时、模型 token 成本和后端运行依赖。 |

---

## 后端 Docker 构建缓存

后端镜像拆成两层：依赖基础镜像 `backend/Dockerfile.deps` 和业务代码镜像 `backend/Dockerfile`。依赖基础镜像包含 apt、Python 依赖、Playwright 和 Chromium，只有 `requirements*.txt`、系统依赖或浏览器依赖变化时才需要重建：

```bash
docker build -f backend/Dockerfile.deps \
  -t legal-compliance-backend-deps:local \
  --build-arg INSTALL_PLAYWRIGHT=true \
  backend
```

日常只改后端业务代码时，直接重建/启动 backend，不会重新下载 apt、pip 或 Chromium：

```bash
docker compose build backend
docker compose up -d backend
```

本地开发可继续使用 `docker-compose.dev.yml`，它会把 `./backend` 挂载到容器并启用 `uvicorn --reload`。

---

## 自动化回归测试（管理端 API）

前端为 Vite + React，关键表单/管理端纯函数使用 **Vitest** 做轻量单测；端到端回归仍以 **后端 pytest + httpx AsyncClient** 为主，覆盖登录、项目/关键词/账号等管理端接口。

### 为什么用 PostgreSQL 而不是 SQLite？

ORM 使用 PostgreSQL 的 `UUID`、`ARRAY` 等类型，`create_all` 无法在 SQLite 上复现同一 schema。测试使用**独立测试库**（本地 Docker 或 CI 服务）。

### 一键启动测试数据库（示例）

```bash
docker run -d --rm --name lca-test-pg -p 54332:5432 \
  -e POSTGRES_USER=compliance -e POSTGRES_PASSWORD=test -e POSTGRES_DB=compliance_test \
  postgres:16-alpine
```

### 运行测试

```bash
cd backend
python3 -m pip install -r requirements.txt -r requirements-dev.txt
export TEST_DATABASE_URL=postgresql://compliance:test@127.0.0.1:54332/compliance_test
export SECRET_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
python3 -m pytest -v
```

说明：

- `SECRET_KEY` 需为 **64 位 hex**（32 字节），与生产环境变量含义一致。
- `pytest.ini` 中已配置 `addopts = -p no:langsmith`，避免第三方 pytest 插件干扰 asyncio 事件循环（若仍加载可尝试 `PYTEST_ADDOPTS` 覆盖）。

### 测试范围摘要

| 用例 | 覆盖点 |
|------|--------|
| `test_login_success_and_fail` | 管理员登录成功 / 错误密码 401 |
| `test_projects_crud` | 项目创建、更新、归档（DELETE）、列表不可见已归档 |
| `test_projects_forbidden_for_reviewer` | 非超级管理员 403 |
| `test_keywords_crud_and_batch` | 关键词增删改、批量导入（去重/空行跳过） |
| `test_admins_create_update_reset_delete_rules` | 账号创建、改密登录、改角色、不可停用/删除自己、删除其他 super |
| `test_cannot_delete_last_super_admin` | 删除保护（仅剩一名超级管理员时不可删除自身） |

测试不调用外部大模型；仅 HTTP + PostgreSQL。

## 前端单元测试（Vitest）

```bash
cd frontend
npm ci
npm run test
```

- 覆盖 `formRules`（密码强度规则、告警邮箱列表校验）与管理端相关的 `isCurrentAdminRow` 纯函数。
- 开发时可使用 `npm run test:watch`。

## CI（GitHub Actions）

仓库根目录 `.github/workflows/ci.yml` 在 **push** 与 **pull_request** 时运行：

- **Backend**：启动 `postgres:16-alpine` 服务（`pg_isready` 健康检查），设置 `TEST_DATABASE_URL` 与 `SECRET_KEY`，安装依赖后执行 `pytest`。
- **Frontend**：`npm ci` → `npm run test` → `npm run build`（Node 20，缓存 npm）。

各 job 均设 `timeout-minutes`，并发组 `cancel-in-progress` 避免重复 PR 排队浪费。

**本地近似 CI 顺序**：`make ci-local`（单线程串联；CI 上 backend 与 frontend 为并行 job）。
