import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault('DATABASE_URL', 'postgresql://postgres:admin123%40kf@localhost:5432/schedule_test')

from app.models.database import Base, engine, SessionLocal, init_db
from app.models.user import User


def setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def _init_default_data():
    from init_db import init_default_data
    init_default_data()


def test_init_db_creates_tables():
    from sqlalchemy import inspect as sa_inspect

    init_db()
    tables = set(sa_inspect(engine).get_table_names())
    assert {'users', 'roles', 'employees', 'schedules', 'daily_reports'} <= tables


def test_init_default_data_creates_admin():
    _init_default_data()
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == "admin").first()
        assert admin is not None
        assert admin.role == "admin"
        assert admin.is_active == True
    finally:
        db.close()


def test_init_default_data_not_duplicate_admin():
    _init_default_data()
    _init_default_data()
    db = SessionLocal()
    try:
        admin_count = db.query(User).filter(User.username == "admin").count()
        assert admin_count == 1
    finally:
        db.close()


def test_migration_adds_missing_columns():
    """测试数据库迁移：为旧版 users 表补齐缺失的列"""
    from sqlalchemy import inspect as sa_inspect, text

    # 创建一个只有基础列的旧版 users 表
    with engine.connect() as conn:
        conn.execute(text("DROP TABLE IF EXISTS users CASCADE"))
        conn.execute(text("""
            CREATE TABLE users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(50) UNIQUE,
                password_hash VARCHAR(255),
                display_name VARCHAR(50),
                role VARCHAR(20) DEFAULT 'user',
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP,
                updated_at TIMESTAMP
            )
        """))
        conn.execute(text(
            "INSERT INTO users (username, password_hash, role) VALUES ('legacy', 'x', 'user')"
        ))
        conn.commit()

    # 运行迁移
    init_db()

    inspector = sa_inspect(engine)
    columns = [col['name'] for col in inspector.get_columns('users')]
    for expected in ('dept', 'department_group_id', 'role_id'):
        assert expected in columns

    # 已有用户数据保留
    db = SessionLocal()
    try:
        legacy = db.query(User).filter(User.username == 'legacy').first()
        assert legacy is not None
    finally:
        db.close()


def test_marketing_composite_indexes_created():
    from sqlalchemy import inspect as sa_inspect

    init_db()
    names = {index["name"] for index in sa_inspect(engine).get_indexes("marketing_details")}
    assert "ix_marketing_details_finish_date_kf_id" in names
    assert "ix_marketing_details_finish_date_data_type" in names
