from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import query, health
from app.api.admin import auth, dashboard, projects, queries, knowledge, config, keywords, admins
from app.db import engine
from app import models  # noqa: F401 ensure models are imported for Alembic

app = FastAPI(
    title="法务合规审核助手",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 内网工具，允许所有来源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 公开接口
app.include_router(health.router, prefix="/api")
app.include_router(query.router, prefix="/api")

# 后台接口
app.include_router(auth.router, prefix="/api/admin")
app.include_router(dashboard.router, prefix="/api/admin")
app.include_router(projects.router, prefix="/api/admin")
app.include_router(queries.router, prefix="/api/admin")
app.include_router(knowledge.router, prefix="/api/admin")
app.include_router(config.router, prefix="/api/admin")
app.include_router(keywords.router, prefix="/api/admin")
app.include_router(admins.router, prefix="/api/admin")
