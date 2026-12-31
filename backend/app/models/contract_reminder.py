from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Integer, JSON, String, Text,
)
from sqlalchemy.sql import func
from app.models.database import Base


class ContractRosterEntry(Base):
    __tablename__ = "contract_roster_entries"

    id = Column(Integer, primary_key=True, index=True)
    import_batch_id = Column(Integer, nullable=True, index=True)
    source_row = Column(Integer, nullable=True)
    seq = Column(Integer, nullable=True, index=True)
    name = Column(String(100), nullable=False, index=True)
    id_card = Column(String(64), nullable=True, index=True)
    phone = Column(String(64), nullable=True, index=True)
    city = Column(String(100), nullable=True, index=True)
    district = Column(String(100), nullable=True)
    department = Column(String(200), nullable=True, index=True)
    position_level = Column(String(200), nullable=True, index=True)
    contract_end_raw = Column(String(100), nullable=True)
    contract_end_date = Column(Date, nullable=True, index=True)
    contract_kind = Column(String(20), nullable=False, default="blank", index=True)
    subject_key = Column(String(80), nullable=False, index=True)
    data = Column(JSON, nullable=False, default=dict)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class ContractRosterImport(Base):
    __tablename__ = "contract_roster_imports"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    imported_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    imported_at = Column(DateTime, server_default=func.now())
    total_rows = Column(Integer, nullable=False, default=0)
    imported_rows = Column(Integer, nullable=False, default=0)
    skipped_rows = Column(Integer, nullable=False, default=0)
    warning_rows = Column(Integer, nullable=False, default=0)
    errors = Column(JSON, nullable=True)
    warnings = Column(JSON, nullable=True)


class ContractReminderSetting(Base):
    __tablename__ = "contract_reminder_settings"

    id = Column(Integer, primary_key=True, default=1)
    enabled = Column(Boolean, nullable=False, default=False)
    advance_days = Column(JSON, nullable=False, default=lambda: [60])
    send_time = Column(String(5), nullable=False, default="09:00")
    timezone = Column(String(64), nullable=False, default="Asia/Shanghai")
    webhook_url_encrypted = Column(Text, nullable=True)
    webhook_url_masked = Column(String(500), nullable=True)
    message_type = Column(String(20), nullable=False, default="text")
    title = Column(String(200), nullable=False, default="【合约到期提醒】")
    content_template = Column(Text, nullable=False, default="")
    last_run_at = Column(DateTime, nullable=True)
    last_run_status = Column(String(20), nullable=True)
    last_run_message = Column(Text, nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class ContractReminderRun(Base):
    __tablename__ = "contract_reminder_runs"

    id = Column(Integer, primary_key=True, index=True)
    trigger = Column(String(20), nullable=False, default="schedule", index=True)
    run_date = Column(Date, nullable=False, index=True)
    scheduled_time = Column(String(5), nullable=True)
    started_at = Column(DateTime, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)
    status = Column(String(20), nullable=False, default="running")
    total = Column(Integer, nullable=False, default=0)
    sent = Column(Integer, nullable=False, default=0)
    failed = Column(Integer, nullable=False, default=0)
    skipped = Column(Integer, nullable=False, default=0)
    message = Column(Text, nullable=True)
    triggered_by = Column(Integer, ForeignKey("users.id"), nullable=True)


class ContractReminderDelivery(Base):
    __tablename__ = "contract_reminder_deliveries"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("contract_reminder_runs.id"), nullable=True, index=True)
    entry_id = Column(Integer, nullable=True, index=True)
    subject_key = Column(String(80), nullable=False, index=True)
    dedupe_key = Column(String(200), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    department = Column(String(200), nullable=True)
    position_level = Column(String(200), nullable=True)
    contract_end_date = Column(Date, nullable=True, index=True)
    trigger_type = Column(String(20), nullable=False, default="threshold")
    threshold_days = Column(Integer, nullable=True)
    reminder_date = Column(Date, nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending", index=True)
    content = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    sent_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)
    cancelled_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
