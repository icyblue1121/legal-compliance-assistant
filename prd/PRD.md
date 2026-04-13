# 产品需求文档（PRD）
# 法务合规审核助手 Legal Compliance Assistant

**版本**：v1.0  
**日期**：2026-04-09  

---

## 目录

1. [产品概述](#1-产品概述)
2. [用户角色](#2-用户角色)
3. [功能模块](#3-功能模块)
4. [数据模型](#4-数据模型)
5. [API 接口规范](#5-api-接口规范)
6. [非功能性需求](#6-非功能性需求)
7. [配置管理规范](#7-配置管理规范)
8. [部署架构](#8-部署架构)
9. [开发阶段划分](#9-开发阶段划分)
10. [验收标准](#10-验收标准)

---

## 1. 产品概述

### 1.1 背景

公司法务部门经常需要对广告文案和游戏运营活动进行合规审核，现有流程依赖人工逐条比对法规，效率低且存在遗漏风险。本产品借助 LLM + RAG 技术，将合规规则、历史案例、法规条文向量化，实现自动化结构化审核，并提供后台人工介入机制。此外还可以整合进项目管理流程和小闪聊天对话，便于研发和发行团队随时检查活动设计与宣传文案是否有法律风险。

### 1.2 产品定位

- **类型**：公司内网工具，不对外提供服务
- **核心价值**：广告文案合规初审自动化 + 游戏运营合规问答
- **使用场景**：运营人员提交内容获取合规意见，法务负责人在后台处理高风险问题

### 1.3 核心特性

| 特性 | 说明 |
|------|------|
| 多模态输入 | 支持纯文字、图片（海报/banner）、文件（PDF/Word/Excel）上传 |
| RAG 增强回复 | 基于本地向量数据库检索相关法规/案例，提升回复准确性 |
| 结构化输出 | 统一格式输出风险等级、违规点、法条引用、修改建议 |
| 多项目管理 | 按业务线/产品隔离知识库和审核记录 |
| 高风险告警 | 双重过滤（AI 评分 + 关键词）触发后台红点 + 邮件通知 |
| 人工介入 | 管理员可对 AI 回复附加人工意见（不覆盖原回复） |
| 全配置化 | 所有外部 API 密钥、模型参数均可在后台 UI 中配置，无需修改代码 |

---

## 2. 用户角色

| 角色 | 访问范围 | 说明 |
|------|----------|------|
| **普通用户** | 前台提问界面 | 内网免登录访问，选择项目后提交审核请求 |
| **审核员** | 后台管理界面（受限） | 查看记录、添加人工批注、处理高风险待办 |
| **超级管理员** | 后台全部功能 | 项目管理、知识库管理、系统配置、账号管理 |

---

## 3. 功能模块

### 3.1 前台：合规审核提问界面

#### 3.1.1 提问入口

- **项目选择**：下拉菜单选择所属项目（由管理员创建）
- **输入区域**：
  - 文本框：粘贴广告文案或描述运营问题，无字数上限
  - 文件上传：支持 PDF、Word（.docx）、Excel（.xlsx/.xls）、图片（PNG/JPG/WEBP），单次最多 5 个文件，单文件不超过 20MB
- **提交按钮**：点击后显示加载动画，等待 AI 回复

#### 3.1.2 结构化回复展示

回复必须包含以下结构，以卡片形式展示：

```
┌──────────────────────────────────────────────┐
│  风险等级：🔴 高风险（AI 评分：87/100）        │
├──────────────────────────────────────────────┤
│  违规点列表                                   │
│  ① [高] 使用"最低价"极限词                   │
│     依据：《广告法》第9条第3款                │
│  ② [中] 活动奖励未注明适用条件               │
│     依据：内部合规规则 §3.2                   │
├──────────────────────────────────────────────┤
│  修改建议                                     │
│  · 将"最低价"替换为具体金额或"优惠价"         │
│  · 补充活动时间限制说明                       │
├──────────────────────────────────────────────┤
│  参考依据                                     │
│  · 广告法合规手册_v3.pdf（第12页）            │
│  · 历史案例_极限词警告_2023.docx              │
└──────────────────────────────────────────────┘
```

- **高风险提示**：风险等级为"高"时，页面显示醒目提示："本内容已标记为高风险，法务人员将跟进处理"
- **历史记录**：前台不展示历史记录（后台查看）

---

### 3.2 后台：管理看板

#### 3.2.1 登录

- 账号密码登录（用户名 + 密码）
- JWT Token 鉴权，有效期 8 小时
- 超级管理员初始账号通过环境变量配置（`ADMIN_USERNAME` / `ADMIN_PASSWORD`）

#### 3.2.2 看板首页（Dashboard）

以项目卡片为核心，每张卡片展示：

| 指标 | 说明 |
|------|------|
| 项目名称 | 可点击进入项目详情 |
| 今日提问数 | 当日该项目下的查询总数 |
| 高风险待处理 | 未处理的高风险记录数，红色角标 |
| 本周趋势 | 迷你折线图，显示近7日提问量 |
| 知识库状态 | 已索引文件数 / 总文件数 |

看板顶部全局指标：
- 今日全局提问总数
- 全局高风险待处理总数（醒目红色数字）
- 近7日提问趋势图

#### 3.2.3 项目详情页：提问记录列表

字段：

| 字段 | 说明 |
|------|------|
| 时间 | 提交时间 |
| 内容摘要 | 输入文本前50字 |
| 风险等级 | 🔴高 / 🟡中 / 🟢低 |
| AI 评分 | 0-100 |
| 触发关键词 | 命中的高风险词（如有） |
| 状态 | 待处理 / 已批注 / 已忽略 |
| 操作 | 查看详情 / 批注 / 标记已忽略 |

筛选和搜索：
- 按风险等级筛选
- 按状态筛选（仅高风险待处理）
- 按时间范围筛选
- 全文搜索（关键词匹配输入内容摘要）

#### 3.2.4 提问详情页

- 完整输入内容（含上传文件预览/下载链接）
- AI 完整回复（结构化展示，与前台一致）
- 参考来源文件列表（可点击查看文件名）
- **人工批注区**：富文本输入框，支持添加批注（独立存储，不影响 AI 回复）；显示批注历史（操作人、时间）
- **状态操作按钮**：标记为已处理 / 标记为忽略

#### 3.2.5 项目管理

超级管理员可执行：

- 创建项目（名称、描述、所属联系人邮件）
- 编辑项目（名称、描述、高风险阈值、告警邮件列表）
- 归档/删除项目
- 每个项目独立配置：
  - `risk_score_threshold`：AI 评分超过该值触发高风险（默认 75）
  - `risk_keywords`：项目级自定义高风险关键词列表（每行一个）
  - `alert_emails`：告警邮件收件人列表（逗号分隔）

#### 3.2.6 知识库管理

按项目隔离，每个项目独立知识库：

- **文件列表**：文件名、格式、大小、上传时间、索引状态（待索引/索引中/已索引/索引失败）、分块数
- **上传文件**：拖拽或点击上传，支持 PDF/DOCX/XLSX，单次最多 20 个文件
- **重新索引**：对已上传文件重新执行向量化
- **删除文件**：删除文件及对应向量数据
- **全局关键词库**：系统级高风险关键词（所有项目共享），超级管理员维护

#### 3.2.7 系统配置（超级管理员）

所有外部 API 和系统参数均在此页面配置，**实时生效，无需重启服务**：

**LLM 配置**

| 配置项 | 类型 | 说明 |
|--------|------|------|
| `LLM_PROVIDER` | 选项 | openai / anthropic / azure_openai / custom |
| `LLM_API_KEY` | 密码框（脱敏显示） | 对应 Provider 的 API Key |
| `LLM_API_BASE_URL` | 文本 | 自定义 Base URL（用于 Azure/代理/私有化部署） |
| `LLM_MODEL` | 文本 | 模型名称，如 `claude-3-5-sonnet-20241022` |
| `LLM_MAX_TOKENS` | 数字 | 最大输出 token 数，默认 2048 |
| `LLM_TEMPERATURE` | 数字（0-1） | 温度，默认 0.3 |

**Embedding 配置**

| 配置项 | 类型 | 说明 |
|--------|------|------|
| `EMBEDDING_PROVIDER` | 选项 | openai / azure_openai / custom |
| `EMBEDDING_API_KEY` | 密码框 | Embedding API Key（可与 LLM 不同） |
| `EMBEDDING_API_BASE_URL` | 文本 | 自定义 Base URL |
| `EMBEDDING_MODEL` | 文本 | 模型名称，如 `text-embedding-3-small` |

**RAG 配置**

| 配置项 | 类型 | 说明 |
|--------|------|------|
| `RAG_TOP_K` | 数字 | 检索相关文档数量，默认 5 |
| `RAG_CHUNK_SIZE` | 数字 | 分块大小（tokens），默认 800 |
| `RAG_CHUNK_OVERLAP` | 数字 | 分块重叠（tokens），默认 100 |

**告警配置**

| 配置项 | 类型 | 说明 |
|--------|------|------|
| `SMTP_HOST` | 文本 | 邮件服务器地址 |
| `SMTP_PORT` | 数字 | 默认 465 |
| `SMTP_USERNAME` | 文本 | 发件人账号 |
| `SMTP_PASSWORD` | 密码框 | 发件人密码 |
| `SMTP_FROM_EMAIL` | 文本 | 发件人显示地址 |
| `ALERT_ENABLED` | 开关 | 全局开关，是否启用邮件告警 |

**风险判断配置（全局默认值）**

| 配置项 | 类型 | 说明 |
|--------|------|------|
| `DEFAULT_RISK_THRESHOLD` | 数字（0-100） | 全局默认高风险阈值，默认 75 |

**配置存储**：配置项保存在 PostgreSQL `system_config` 表中（KV 结构），API Key 等敏感字段加密存储（AES-256），前端展示时脱敏。

#### 3.2.8 账号管理（超级管理员）

- 创建管理员账号（用户名、密码、角色）
- 重置密码
- 启用/禁用账号
- 角色：`super_admin` / `reviewer`

---

### 3.3 风险判断引擎

#### 3.3.1 双重过滤逻辑

```
输入内容
    ↓
第一层：关键词过滤
  · 全局关键词库 + 项目级关键词
  · 命中任意关键词 → keyword_triggered = true
    ↓
第二层：AI 评分
  · LLM 返回 risk_score（0-100）
    ↓
风险等级判定：
  · risk_score >= project.risk_score_threshold（默认75）OR keyword_triggered
    → 高风险（requires_review = true，触发告警）
  · 50 <= risk_score < 75
    → 中风险
  · risk_score < 50
    → 低风险
```

#### 3.3.2 AI Prompt 规范

系统 Prompt 包含：
1. 角色定位（资深广告法/游戏监管合规专家）
2. 输出格式约束（强制 JSON Schema）
3. RAG 检索到的相关规则（动态注入）
4. 风险评分说明（0-100，含评分维度）

输出 JSON Schema：

```json
{
  "risk_score": 87,
  "risk_level": "高",
  "violations": [
    {
      "description": "使用极限词「最低价」",
      "law_ref": "《广告法》第9条第3款",
      "severity": "高"
    }
  ],
  "suggestions": [
    "将「最低价」替换为具体金额或「优惠价」"
  ],
  "rag_sources": ["广告法合规手册_v3.pdf"],
  "summary": "一句话总结"
}
```

---

### 3.4 知识库处理流程

```
上传文件
    ↓
格式解析
  · PDF    → pymupdf（保留结构，提取文字+表格）
  · DOCX   → python-docx（段落+表格）
  · XLSX   → pandas（每行转为描述性文本段落）
    ↓
文本清洗（去除页眉页脚、空白行、乱码）
    ↓
智能分块（LangChain RecursiveCharacterTextSplitter）
  · chunk_size = RAG_CHUNK_SIZE（可配置）
  · chunk_overlap = RAG_CHUNK_OVERLAP（可配置）
    ↓
批量 Embedding（EMBEDDING_MODEL，可配置）
    ↓
写入 ChromaDB（collection = f"project_{project_id}"）
    ↓
更新 knowledge_files 表（状态=已索引，chunk_count=N）
```

---

### 3.5 告警流程

```
记录写入数据库（requires_review = true）
    ↓
异步任务触发
    ↓
① 后台红点：查询未处理高风险记录数，实时更新看板角标
② 邮件告警（ALERT_ENABLED = true 时）：
   · 收件人：项目 alert_emails + 全局配置收件人
   · 邮件内容：项目名、提交时间、内容摘要（前100字）、AI评分、直达后台链接
```

---

## 4. 数据模型

### 4.1 完整表结构

```sql
-- 项目表
CREATE TABLE projects (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(100) NOT NULL UNIQUE,
    description     TEXT,
    risk_threshold  INT NOT NULL DEFAULT 75,   -- 高风险阈值 0-100
    risk_keywords   TEXT[],                    -- 项目级关键词数组
    alert_emails    TEXT[],                    -- 告警邮件列表
    is_archived     BOOLEAN DEFAULT false,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

-- 提问/审核记录表
CREATE TABLE queries (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id          UUID REFERENCES projects(id),
    input_text          TEXT,
    file_paths          TEXT[],                -- 上传文件存储路径
    ai_response         JSONB,                 -- 完整结构化 AI 回复
    risk_score          INT,                   -- 0-100
    risk_level          VARCHAR(10),           -- 高/中/低
    keyword_triggered   BOOLEAN DEFAULT false,
    triggered_keywords  TEXT[],                -- 实际命中的关键词
    requires_review     BOOLEAN DEFAULT false,
    human_notes         JSONB DEFAULT '[]',    -- [{author, content, created_at}]
    status              VARCHAR(20) DEFAULT 'pending', -- pending/reviewed/dismissed
    reviewed_by         VARCHAR(100),
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    reviewed_at         TIMESTAMPTZ
);

-- 知识库文件表
CREATE TABLE knowledge_files (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id      UUID REFERENCES projects(id),
    filename        VARCHAR(255) NOT NULL,
    file_type       VARCHAR(20),               -- pdf/docx/xlsx
    file_size       BIGINT,
    storage_path    TEXT NOT NULL,
    chunk_count     INT DEFAULT 0,
    status          VARCHAR(20) DEFAULT 'pending', -- pending/indexing/indexed/failed
    error_message   TEXT,
    uploaded_at     TIMESTAMPTZ DEFAULT NOW(),
    indexed_at      TIMESTAMPTZ
);

-- 系统配置表（KV）
CREATE TABLE system_config (
    key         VARCHAR(100) PRIMARY KEY,
    value       TEXT,                          -- 敏感字段 AES-256 加密
    is_secret   BOOLEAN DEFAULT false,
    updated_by  VARCHAR(100),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

-- 全局高风险关键词表
CREATE TABLE global_keywords (
    id          SERIAL PRIMARY KEY,
    keyword     VARCHAR(200) NOT NULL UNIQUE,
    category    VARCHAR(50),                   -- 极限词/违禁词/敏感词
    created_by  VARCHAR(100),
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- 管理员账号表
CREATE TABLE admins (
    id              SERIAL PRIMARY KEY,
    username        VARCHAR(100) NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,             -- bcrypt
    role            VARCHAR(20) DEFAULT 'reviewer', -- super_admin/reviewer
    is_active       BOOLEAN DEFAULT true,
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
```

---

## 5. API 接口规范

### 5.1 前台接口（无需鉴权）

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/projects` | 获取项目列表（仅返回 id、name） |
| POST | `/api/query` | 提交审核请求 |

**POST /api/query 请求体（multipart/form-data）：**

```
project_id: UUID
text: string（可选，与文件二选一或同时提交）
files: File[]（可选）
```

**响应体：**

```json
{
  "query_id": "uuid",
  "risk_level": "高",
  "risk_score": 87,
  "violations": [...],
  "suggestions": [...],
  "rag_sources": [...],
  "summary": "...",
  "requires_review": true
}
```

### 5.2 后台接口（需 JWT 鉴权）

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| POST | `/api/admin/login` | 公开 | 登录获取 Token |
| GET | `/api/admin/dashboard` | 审核员+ | 看板数据 |
| GET | `/api/admin/projects` | 审核员+ | 项目列表 |
| POST | `/api/admin/projects` | 超管 | 创建项目 |
| PUT | `/api/admin/projects/{id}` | 超管 | 更新项目 |
| DELETE | `/api/admin/projects/{id}` | 超管 | 归档项目 |
| GET | `/api/admin/queries` | 审核员+ | 记录列表（支持筛选） |
| GET | `/api/admin/queries/{id}` | 审核员+ | 记录详情 |
| POST | `/api/admin/queries/{id}/notes` | 审核员+ | 添加人工批注 |
| PUT | `/api/admin/queries/{id}/status` | 审核员+ | 更新状态 |
| GET | `/api/admin/knowledge/{project_id}` | 超管 | 文件列表 |
| POST | `/api/admin/knowledge/{project_id}/upload` | 超管 | 上传文件 |
| POST | `/api/admin/knowledge/{project_id}/reindex/{file_id}` | 超管 | 重新索引 |
| DELETE | `/api/admin/knowledge/{project_id}/{file_id}` | 超管 | 删除文件 |
| GET | `/api/admin/config` | 超管 | 获取系统配置（敏感字段脱敏） |
| PUT | `/api/admin/config` | 超管 | 批量更新配置 |
| GET | `/api/admin/keywords` | 审核员+ | 全局关键词列表 |
| POST | `/api/admin/keywords` | 超管 | 添加关键词 |
| DELETE | `/api/admin/keywords/{id}` | 超管 | 删除关键词 |
| GET | `/api/admin/admins` | 超管 | 账号列表 |
| POST | `/api/admin/admins` | 超管 | 创建账号 |
| PUT | `/api/admin/admins/{id}` | 超管 | 更新账号 |

---

## 6. 非功能性需求

### 6.1 性能

| 指标 | 要求 |
|------|------|
| 审核响应时间 | 纯文字 < 15s，含图片 < 30s（受外部 API 影响） |
| 并发用户 | 支持 10 并发查询 |
| 文件索引时间 | 单个 10MB 文件 < 60s |

### 6.2 安全

- API Key 等敏感配置 AES-256 加密存储在数据库，环境变量仅存储加密主密钥
- 后台 JWT Token 有效期 8 小时，不支持 Refresh Token（内网工具简化处理）
- 文件上传限制：类型白名单（pdf/docx/xlsx/png/jpg/webp），大小 ≤ 20MB/文件
- 上传文件存储在服务器本地，不允许直接通过 URL 访问原始文件（需通过 API 下载）

### 6.3 可靠性

- 数据库 PostgreSQL 每日自动备份到本地 `/backup` 目录
- 知识库向量数据持久化存储（ChromaDB persist_directory）
- LLM API 调用失败时返回明确错误提示，不返回空白页

### 6.4 可维护性

- 所有配置通过后台 UI 修改，无需登录服务器修改配置文件
- 日志：后端结构化日志（JSON），保留最近 30 天
- 健康检查接口：`GET /api/health`，返回数据库连接状态、ChromaDB 状态、LLM API 连通性

---

## 7. 配置管理规范

### 7.1 配置优先级

```
后台 UI 配置（system_config 表）
        ↑ 最高优先级
环境变量（.env / docker-compose env）
        ↑ 初始值/兜底
代码默认值
        ↑ 最低优先级
```

### 7.2 环境变量清单（初始化必填）

```env
# 数据库
DATABASE_URL=postgresql://user:password@db:5432/compliance

# 加密主密钥（用于加密 system_config 中的敏感字段）
SECRET_KEY=<随机32字节hex>

# 初始管理员账号（首次启动使用，之后可在后台修改）
ADMIN_USERNAME=admin
ADMIN_PASSWORD=<初始密码>

# 文件存储路径
UPLOAD_DIR=/app/uploads
CHROMA_PERSIST_DIR=/app/chromadb

# 可选：初始 LLM 配置（也可在后台配置）
LLM_PROVIDER=anthropic
LLM_API_KEY=sk-ant-...
LLM_MODEL=claude-3-5-sonnet-20241022
EMBEDDING_PROVIDER=openai
EMBEDDING_API_KEY=sk-...
EMBEDDING_MODEL=text-embedding-3-small
```

### 7.3 敏感字段列表（存储时加密）

`LLM_API_KEY`、`EMBEDDING_API_KEY`、`SMTP_PASSWORD`

---

## 8. 部署架构

### 8.1 Docker Compose 服务

```yaml
services:
  frontend:
    image: nginx:alpine
    # 托管 React 构建产物
    ports: ["80:80"]

  backend:
    build: ./backend
    ports: ["8000:8000"]
    depends_on: [db]
    volumes:
      - uploads:/app/uploads
      - chromadb:/app/chromadb
    env_file: .env

  db:
    image: postgres:16
    volumes:
      - pgdata:/var/lib/postgresql/data
    environment:
      POSTGRES_DB: compliance
      POSTGRES_USER: ${DB_USER}
      POSTGRES_PASSWORD: ${DB_PASSWORD}

volumes:
  pgdata:
  uploads:
  chromadb:
```

### 8.2 目录结构

```
legal-compliance-assistant/
├── docker-compose.yml
├── .env.example                  # 环境变量模板
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py               # FastAPI 入口
│   │   ├── api/
│   │   │   ├── query.py          # 前台审核接口
│   │   │   └── admin/            # 后台管理接口
│   │   ├── services/
│   │   │   ├── llm.py            # LLM 调用（多 Provider）
│   │   │   ├── embedding.py      # Embedding 调用
│   │   │   ├── rag.py            # RAG 检索
│   │   │   ├── risk.py           # 风险评判引擎
│   │   │   ├── file_parser.py    # 文件解析（PDF/DOCX/XLSX）
│   │   │   ├── knowledge.py      # 知识库管理
│   │   │   └── alert.py          # 告警服务
│   │   ├── models/               # SQLAlchemy ORM 模型
│   │   ├── config.py             # 配置读取逻辑
│   │   └── db.py                 # 数据库连接
│   └── alembic/                  # 数据库迁移
└── frontend/
    ├── Dockerfile
    ├── package.json
    └── src/
        ├── pages/
        │   ├── Query/            # 前台提问页
        │   └── Admin/            # 后台管理页
        │       ├── Dashboard/
        │       ├── Records/
        │       ├── Knowledge/
        │       ├── Config/
        │       └── Accounts/
        └── components/
```

---

## 9. 开发阶段划分

| 阶段 | 内容 | 交付物 |
|------|------|--------|
| **P0** | 项目脚手架：Docker Compose、FastAPI骨架、PostgreSQL、React初始化 | 可启动的空应用 |
| **P1** | 数据库模型 + Alembic 迁移 + 配置管理（DB KV + 环境变量）| 配置系统完整可用 |
| **P2** | 文件解析服务 + ChromaDB 集成 + 知识库上传/索引 API | 知识库可上传和检索 |
| **P3** | LLM 服务（多 Provider）+ RAG 检索 + 审核引擎 + 前台提问界面 | 核心审核功能可用 |
| **P4** | 后台登录 + 看板 + 记录列表 + 详情 + 人工批注 | 后台管理基础可用 |
| **P5** | 高风险告警（红点 + 邮件）+ 知识库管理 UI + 系统配置 UI | 完整产品 |
| **P6** | 图片/海报上传审核（Vision API）+ 健康检查 + 日志 | 多模态 + 生产就绪 |

---

## 10. 验收标准

### 10.1 前台

- [ ] 可选择项目并提交纯文字审核请求，返回结构化回复
- [ ] 可上传图片，AI 正确识别图片中文字并审核
- [ ] 可上传 PDF/DOCX/XLSX 文件作为输入内容进行审核
- [ ] 高风险结果在页面有明显提示
- [ ] 提交后有加载状态，失败时显示友好错误提示

### 10.2 后台

- [ ] 管理员可登录，JWT 鉴权正常
- [ ] 看板展示各项目今日提问数、高风险待处理数
- [ ] 可按项目/风险等级/状态/时间筛选记录
- [ ] 可查看提问详情和完整 AI 回复
- [ ] 可添加人工批注，批注与 AI 回复独立显示
- [ ] 可标记记录为已处理/已忽略

### 10.3 知识库

- [ ] 可上传 PDF/DOCX/XLSX 文件，后台显示索引进度
- [ ] 索引完成后，新的审核请求能检索到该文件内容
- [ ] RAG 来源在回复中正确展示文件名

### 10.4 配置

- [ ] 在系统配置页修改 LLM_API_KEY 后，下一次审核请求使用新密钥
- [ ] API Key 在 UI 中脱敏展示（`sk-ant-***`）
- [ ] 修改风险阈值后，新的审核请求按新阈值判断

### 10.5 告警

- [ ] 高风险记录产生时，后台看板角标实时更新
- [ ] SMTP 配置正确时，高风险记录产生后发送告警邮件

### 10.6 部署

- [ ] `docker compose up -d` 一键启动全部服务
- [ ] 首次启动自动执行数据库迁移
- [ ] `.env.example` 覆盖全部必填环境变量，有注释说明

---

*文档完*
