# PRD 对照核查清单

基于仓库根目录 `PRD.md`（v1.0，2026-04-09）与当前代码实现的简要对照，用于交付收口与迭代排期。

---

## 1. 已完成能力（按模块）

### 1.1 前台

| 能力 | 证据/说明 |
|------|-----------|
| 项目下拉选择 | `GET /api/projects`，`QueryPage.jsx` |
| 纯文字 + 多文件上传（≤5、≤20MB、类型白名单） | `backend/app/api/query.py` |
| PDF/DOCX/XLS/XLSX 作为输入：解析文本并入审核上下文 | `parse_file` + 前台表单 |
| 图片上传走 Vision（Anthropic/OpenAI 多模态） | `llm.py` base64 + `query.py` |
| 结构化回复（风险分、违规点、建议、RAG 来源等） | LLM JSON Schema + 前台卡片展示 |
| 高风险页面提示 | 前台根据风险等级展示警告文案 |
| 加载态与错误提示 | 请求中 loading；HTTP 错误展示 message |

### 1.2 后台

| 能力 | 证据/说明 |
|------|-----------|
| 管理员登录、JWT（8 小时） | `security.py` `ACCESS_TOKEN_EXPIRE_HOURS = 8`，`auth.py` |
| 看板（项目卡片、今日提问、高风险待处理等） | `Dashboard` + `dashboard` API |
| 记录列表筛选（风险、状态、时间等） | `RecordList` + `queries` API |
| 记录详情、人工批注、状态（已处理/忽略） | `RecordDetail` + notes/status API |
| 项目管理 CRUD、项目级阈值/关键词/告警邮箱 | `ProjectsPage` + `projects` API |
| 知识库上传/列表/重索引/删除 | `KnowledgePage` + `knowledge` API |
| 全局关键词维护 | `KeywordsPage` + `keywords` API |
| 系统配置页（LLM/Embedding/RAG/SMTP 等 KV） | `ConfigPage` + `config` API，敏感字段加密存储 |
| 账号管理（角色、重置密码等） | `AccountsPage` + `admins` API；pytest 覆盖关键规则 |

### 1.3 风险引擎

| 能力 | 证据/说明 |
|------|-----------|
| 关键词（全局 + 项目）+ AI 评分双重判定 | `risk.py` + `query.py` |
| 阈值可配置（库表 + 系统默认） | 项目字段 + `system_config` |

### 1.4 告警

| 能力 | 证据/说明 |
|------|-----------|
| 高风险写入后异步邮件（SMTP + 开关 + 收件人合并） | `alert.py`，`BackgroundTasks` |
| 看板展示待处理高风险数量 | Dashboard 聚合（非 WebSocket 实时推送） |

### 1.5 测试 / CI

| 能力 | 证据/说明 |
|------|-----------|
| 后端 pytest（管理端 API，不调用外部 LLM） | `backend/tests/`，`conftest.py` + PostgreSQL |
| 前端 Vitest（表单规则、纯函数） | `formRules.test.js`、`adminIdentity.test.js` |
| GitHub Actions：并行 job — backend（Postgres 服务）+ frontend（test+build） | `.github/workflows/ci.yml` |
| 根目录 `Makefile` 统一本地命令 | `make test-*`、`ci-local` |

### 1.6 部署与运维相关（部分）

| 能力 | 证据/说明 |
|------|-----------|
| Docker Compose（db/backend/frontend） | `docker-compose.yml` |
| 镜像启动：alembic upgrade + 初始管理员 | `backend/Dockerfile` CMD |
| 健康检查：DB、Chroma 目录、LLM/Embedding 探活 | `GET /api/health` |
| 附件下载路径校验（防目录穿越） | `admin/queries.py` `download_query_attachment` |

---

## 2. 未完成或部分完成项（及原因）

| 项 | 状态 | 原因说明 |
|----|------|----------|
| 前台验收：多图同时审核语义 | 已支持 | 上传图片、网页多张主视觉/轮播/海报候选图片与可选网页截图切片会共同进入多模态审核；若模型不支持 Vision，会降级为纯文本并记录图片未被视觉读取 |
| 后台「实时」红点 / 角标 | 部分 | 依赖管理员刷新或重新进入页面；无 WebSocket/SSE |
| PRD 10.1：图片 OCR 正确性 | 需人工 UAT | 依赖外部模型与提示词，自动化测试未覆盖 |
| PRD 6.3：DB 每日备份到 `/backup` | 部分 | Compose 已挂载 `./backup:/backup`，**未内置自动备份任务/cron** |
| PRD 6.3：结构化 JSON 日志、保留 30 天 | 未对齐 | 当前以常规日志为主，未见 JSON 日志与轮转策略落地 |
| PRD 6.2：文件禁止直接 URL 访问 | 已满足思路 | 通过鉴权 API 下载；需部署时确认 nginx 不暴露 `uploads` 静态目录 |
| 端到端（E2E）浏览器测试 | 未做 | 范围外；现依赖 pytest API + Vitest |

---

## 3. 与 PRD 的偏差与建议（按优先级）

### P0 — 上线前建议核实

1. **多附件 + 网页视觉证据**：已支持上传多图、网页多图与可选截图切片合并送入多模态模型；上线前需用实际 Vision 模型做人工 UAT，确认模型对轮播图、长页截图切片中文字的抽取质量。
2. **告警邮件内链接**：`alert.py` 中后台 URL 为占位 `http://内网地址/...`，部署前改为可配置项（如 `PUBLIC_ADMIN_BASE_URL`）以免无效链接。
3. **Preflight**：部署前必须跑通 `GET /api/health`、完成 LLM/Embedding 配置与试审一条（见 README 部署前检查）。

### P1 — 短期增强

1. **备份**：在宿主机 cron 或 sidecar 增加 `pg_dump` 到 `/backup`，与 PRD 6.3 一致。
2. **日志**：接入 JSON 日志与日志轮转（或集中式采集），满足审计与排障。
3. **Dashboard 刷新**：低成本可做轮询；中长期再考虑 SSE。

### P2 — 体验与测试债

1. 增加最小 E2E（Playwright/Cypress）覆盖登录 + 一条审核 happy path。
2. PRD 验收清单（第 10 章）在预发环境逐项勾选并留截图/记录。

---

*文档随实现更新；若 PRD 变更请同步修订本清单。*
