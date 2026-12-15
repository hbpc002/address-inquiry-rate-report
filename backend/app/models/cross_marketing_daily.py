from sqlalchemy import Column, Date, DateTime, Integer, String
from sqlalchemy.sql import func

from app.models.database import Base


class CrossMarketingDaily(Base):
    """交叉营销日报全省汇总（源文件为月初至统计日的累计值）。"""

    __tablename__ = "cross_marketing_daily"

    id = Column(Integer, primary_key=True, index=True)
    report_date = Column(Date, nullable=False, unique=True, index=True, comment="统计日期")
    province = Column(String(50), default="", comment="通报省份名称")
    online_direct = Column(Integer, nullable=False, default=0, comment="客服发展量合计-叠加包")
    package_change = Column(Integer, nullable=False, default=0, comment="客服发展量合计-套餐变更")
    broadband_new = Column(Integer, nullable=False, default=0, comment="客服发展量合计-宽带新装")
    mobile_new = Column(Integer, nullable=False, default=0, comment="客服发展量合计-移网新装")
    terminal = Column(Integer, nullable=False, default=0, comment="客服发展量合计-终端")
    cloud_product = Column(Integer, nullable=False, default=0, comment="客服发展量合计-云智产品")
    downgrade_retention = Column(Integer, nullable=False, default=0, comment="降套维系")
    business_volume = Column(Integer, nullable=False, default=0, comment="业务办理量")
    user_count = Column(Integer, nullable=False, default=0, comment="通报指标-用户量-来话")
    source_filename = Column(String(255))
    import_batch = Column(String(50), index=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
