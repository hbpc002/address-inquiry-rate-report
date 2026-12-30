import os

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from app.models.database import init_db
from app.api import auth, employees, shift_types, schedules, checkins, reports, system, users, work_hour_thresholds, attendance_config, roles, announcements, workloads, salary_config, field_annotations, training_records, department_groups
from app.api import llm_providers, agent, agent_conversations, ui_config, broadband, agent_settings, marketing, marketing_opening, cross_marketing, old_package_migration
from app.api import page_visits, contract_reminders
from app.models.database import SessionLocal
import asyncio
import json
import traceback
from datetime import datetime, timedelta
from app.models.operation_log import OperationLog
try:
    from app.models.app_config import AppConfig
    _HAS_DB_CONFIG = True
except Exception:
    _HAS_DB_CONFIG = False
    _autoclean_config = {'enabled': True, 'retention_days': 90}
from app.utils.logger import log_operation
from app.services.agent_sessions import cleanup_expired_conversations
from app.agent.settings import get_settings
from app.core.config import settings
from app.core.permissions import get_all_permission_keys, get_default_permissions
from app.models.role import Role

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_tags=[
        {"name": "认证", "description": "认证相关接口"},
        {"name": "员工管理", "description": "员工CRUD"},
        {"name": "班次类型管理", "description": "班次类型配置"},
        {"name": "排班管理", "description": "排班相关接口"},
        {"name": "签到记录", "description": "签到记录导入"},
        {"name": "考勤报表", "description": "考勤报表查询"},
        {"name": "用户管理", "description": "系统用户管理"},
        {"name": "工时预警阈值", "description": "工时预警阈值配置"},
        {"name": "考勤配置", "description": "考勤全局配置"},
    ]
)

@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    error_trace = traceback.format_exc()
    print(f"全局异常: {error_trace}")
    return JSONResponse(
        status_code=500,
        content={"detail": f"服务器内部错误: {str(exc)}"
    }
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc: RequestValidationError):
    # 默认处理器在 fastapi 0.104 + pydantic 2.7 下可能因 PydanticUndefined 序列化失败而变成 500
    def _safe(value):
        try:
            json.dumps(value)
            return value
        except (TypeError, ValueError):
            return str(value)

    errors = []
    for err in exc.errors():
        item = {key: _safe(val) for key, val in err.items() if key != "ctx"}
        errors.append(item)
    return JSONResponse(status_code=422, content={"detail": errors})

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(employees.router)
app.include_router(shift_types.router)
app.include_router(schedules.router)
app.include_router(checkins.router)
app.include_router(reports.router)
app.include_router(system.router)
app.include_router(users.router)
app.include_router(department_groups.router)
app.include_router(work_hour_thresholds.router)
app.include_router(attendance_config.router)
app.include_router(roles.router)
app.include_router(announcements.router)
app.include_router(workloads.router)
app.include_router(salary_config.router)
app.include_router(field_annotations.router)
app.include_router(training_records.router)
app.include_router(llm_providers.router)
app.include_router(agent.router)
app.include_router(agent_conversations.router)
app.include_router(ui_config.router)
app.include_router(broadband.router)
app.include_router(marketing.router)
app.include_router(marketing_opening.router)
app.include_router(cross_marketing.router)
app.include_router(old_package_migration.router)
app.include_router(agent_settings.router)
app.include_router(page_visits.router)
app.include_router(contract_reminders.router)

UPLOAD_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads"
)
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=UPLOAD_DIR), name="static")


@app.on_event("startup")
def startup_event():
    init_db()
    _ensure_defaults()
    _migrate_role_permissions()
    # 启动后台日志清理任务
    asyncio.create_task(_log_cleanup_task())
    asyncio.create_task(_agent_conversation_cleanup_task())

def _ensure_defaults():
    if _HAS_DB_CONFIG:
        try:
            db = SessionLocal()
            try:
                if not db.query(AppConfig).filter(AppConfig.key == 'log_autoclean_enabled').first():
                    db.add(AppConfig(key='log_autoclean_enabled', value='true'))
                if not db.query(AppConfig).filter(AppConfig.key == 'log_retention_days').first():
                    db.add(AppConfig(key='log_retention_days', value='90'))
                db.commit()
            finally:
                db.close()
        except Exception:
            pass
    else:
        # 使用内存配置的默认值
        global _autoclean_config
        _autoclean_config = {'enabled': True, 'retention_days': 90}

def _migrate_role_permissions():
    try:
        db = SessionLocal()
        try:
            all_keys = set(get_all_permission_keys())
            for role in db.query(Role).all():
                stored = json.loads(role.permissions or "{}")
                original_keys = set(stored)
                defaults = get_default_permissions(role.name)
                changed = False
                for key in all_keys:
                    if key not in stored:
                        stored[key] = defaults.get(key, False)
                        changed = True
                if stored.get("access_stats.view"):
                    for key in ("access_stats.view_records", "access_stats.view_clicks"):
                        if key not in original_keys:
                            stored[key] = True
                            changed = True
                if changed:
                    role.permissions = json.dumps(stored, ensure_ascii=False)
            db.commit()
        finally:
            db.close()
    except Exception:
        pass

async def _log_cleanup_task():
    while True:
        try:
            if _HAS_DB_CONFIG:
                db = SessionLocal()
                try:
                    en = db.query(AppConfig).filter(AppConfig.key == 'log_autoclean_enabled').first()
                    enabled = en.value.lower() == 'true' if en and en.value else True
                    r = db.query(AppConfig).filter(AppConfig.key == 'log_retention_days').first()
                    retention_days = int(r.value) if r and r.value and str(r.value).isdigit() else 90
                finally:
                    db.close()
            else:
                enabled = _autoclean_config.get('enabled', True)
                retention_days = _autoclean_config.get('retention_days', 90)

            if enabled:
                cutoff = datetime.utcnow() - timedelta(days=retention_days)
                if _HAS_DB_CONFIG:
                    db2 = SessionLocal()
                    try:
                        db2.query(OperationLog).filter(OperationLog.created_at < cutoff).delete()
                        db2.commit()
                    finally:
                        db2.close()
        except Exception:
            pass
        await asyncio.sleep(60 * 60 * 24)


async def _agent_conversation_cleanup_task():
    while True:
        try:
            db = SessionLocal()
            try:
                settings = get_settings(db)
                retention_days = int(settings.get("conversation_retention_days", 180) or 0)
                cleanup_expired_conversations(db, retention_days)
            finally:
                db.close()
        except Exception:
            pass
        await asyncio.sleep(60 * 60 * 24)


@app.get("/")
def root():
    return {"message": "客户服务中心运营管理平台 API"}


@app.get("/health")
def health_check():
    return {"status": "ok"}
