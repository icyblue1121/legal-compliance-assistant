from __future__ import annotations
from sqlalchemy import String, Text, Integer, BigInteger, Boolean, ForeignKey, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB, UUID
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.db import Base


class KnowledgeFile(Base):
    __tablename__ = "knowledge_files"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[Optional[str]] = mapped_column(String(20))  # pdf/docx/xlsx/md/txt
    file_size: Mapped[Optional[int]] = mapped_column(BigInteger)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    chunk_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    chunk_params: Mapped[dict] = mapped_column(JSONB, default=dict)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    # 清单/基线类文件整份注入 prompt，不走 top-k 检索，确保规则不被遗漏
    full_inject: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending/indexing/indexed/failed
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    indexed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="knowledge_files")
