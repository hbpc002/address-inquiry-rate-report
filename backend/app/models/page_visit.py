from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.sql import func
from app.models.database import Base


class PageVisit(Base):
    __tablename__ = "page_visits"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    username = Column(String(50), nullable=False)
    display_name = Column(String(50))
    system_role = Column(String(50), index=True)
    page_key = Column(String(100), nullable=False, index=True)
    page_path = Column(String(255))
    page_title = Column(String(100))
    tab_key = Column(String(100))
    tab_title = Column(String(100))
    enter_at = Column(DateTime, server_default=func.now(), index=True)
    last_seen_at = Column(DateTime, server_default=func.now())
    leave_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Integer, default=0)
    created_at = Column(DateTime, server_default=func.now())
