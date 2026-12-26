from sqlalchemy import Boolean, Column, Date, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.sql import func

from app.models.database import Base


class OldPackageMigrationRecord(Base):
    """旧套餐迁转接触明细（T-2 日源查询结果）。"""

    __tablename__ = "old_package_migration_records"
    __table_args__ = (
        UniqueConstraint("record_date", "contact_id", name="uq_old_package_migration_date_contact"),
    )

    id = Column(Integer, primary_key=True, index=True)
    contact_id = Column(String(100), nullable=False, index=True, comment="接触ID")
    record_date = Column(Date, nullable=False, index=True, comment="数据日期（月+日）")
    month_id = Column(String(6), index=True, comment="月份 YYYYMM")
    day_id = Column(String(2), comment="两位日")
    code_contact_direction = Column(String(20), comment="呼入/呼出/呼出失败/呼入失败")
    user_code = Column(String(50), index=True, comment="客服工号")
    create_name = Column(String(100), comment="员工姓名")
    service_no = Column(String(100), index=True, comment="业务号码")
    hit_user_info = Column(Boolean, nullable=False, default=False, comment="命中用户标签宽表")
    hit_old_product = Column(Boolean, nullable=False, default=False, comment="命中旧产品清单")
    hit_xs = Column(Boolean, nullable=False, default=False, comment="命中线上直办表")
    old_product_id = Column(String(100), comment="旧产品ID")
    old_product_name = Column(String(255), comment="旧产品名称")
    new_product_id = Column(String(100), comment="新产品ID")
    new_product_name = Column(String(255), comment="新产品名称")
    import_batch = Column(String(50), index=True)
    created_at = Column(DateTime, server_default=func.now())
