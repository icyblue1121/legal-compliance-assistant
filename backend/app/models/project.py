from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import String, Text, Integer, Boolean, ARRAY, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID

from app.db import Base


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[Optional[str]] = mapped_column(Text)
    risk_threshold: Mapped[int] = mapped_column(Integer, default=75)
    risk_keywords: Mapped[Optional[List[str]]] = mapped_column(ARRAY(Text))
    alert_emails: Mapped[Optional[List[str]]] = mapped_column(ARRAY(Text))
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    queries: Mapped[List["Query"]] = relationship(back_populates="project")
    knowledge_files: Mapped[List["KnowledgeFile"]] = relationship(back_populates="project")
