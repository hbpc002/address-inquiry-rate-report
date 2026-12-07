import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://postgres:admin123%40kf@localhost:5432/schedule_test",
)

import pytest  # noqa: E402

# 确保所有模型都注册到 Base.metadata，避免测试里 create_all/drop_all 因缺少被引用的表而失败
import app.models  # noqa: E402,F401
import app.models.announcement  # noqa: E402,F401
import app.models.app_config  # noqa: E402,F401
import app.models.role  # noqa: E402,F401
import app.models.salary_config  # noqa: E402,F401
import app.models.workload  # noqa: E402,F401
from app.core.security import get_current_user  # noqa: E402
from app.main import app  # noqa: E402
from app.models.database import SessionLocal, engine  # noqa: E402
from app.models.user import User  # noqa: E402

_DEFAULT_ADMIN = {
    "id": 1,
    "username": "admin",
    "role": "admin",
    "is_system": True,
    "permissions": "{}",
}


def _default_admin_user():
    return _DEFAULT_ADMIN


@pytest.fixture(autouse=True)
def _ensure_shared_test_state():
    """模块间共享同一个测试库时，保证登录覆盖与 admin 用户始终存在。"""
    app.dependency_overrides.setdefault(get_current_user, _default_admin_user)

    from sqlalchemy import inspect
    if "users" in inspect(engine).get_table_names():
        db = SessionLocal()
        try:
            if not db.query(User).filter(User.id == 1).first():
                db.add(User(id=1, username="admin", password_hash="x", role="admin", is_active=True))
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()
    yield
