from sqlalchemy import Column, Integer, String, DateTime, JSON, ForeignKey
from sqlalchemy.sql import func
from app.models.database import Base


class ClickEvent(Base):
    __tablename__ = "click_events"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), index=True)
    visit_id = Column(Integer, ForeignKey("page_visits.id"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    username = Column(String(50), nullable=False)
    display_name = Column(String(50))
    system_role = Column(String(50), index=True)
    page_key = Column(String(100), index=True)
    page_path = Column(String(255))
    page_title = Column(String(100))
    tab_key = Column(String(100))
    tab_title = Column(String(100))
    event_key = Column(String(200), nullable=False, index=True)
    event_label = Column(String(200))
    event_context = Column(JSON)
    event_type = Column(String(20), default="click")
    event_time = Column(DateTime, server_default=func.now(), index=True)
    created_at = Column(DateTime, server_default=func.now())
