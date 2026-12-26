import json

from fastapi import HTTPException
from sqlalchemy import false, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.checkin import Checkin
from app.models.daily_report import DailyReport
from app.models.department_group import DepartmentGroup, DepartmentGroupPath
from app.models.employee import Employee
from app.models.marketing_detail import MarketingDetail
from app.models.marketing_opening import MarketingOpeningRecord
from app.models.old_package_migration import OldPackageMigrationRecord
from app.models.schedule import Schedule
from app.models.seamless_order import SeamlessOrder
from app.models.training_record import TrainingRecord
from app.models.workload import Workload
from app.core.team_identity import effective_dept, effective_dept_expr


ALL_SCOPE = "all"
DEPT_SCOPE = "dept"

DATA_SCOPE_MODULES = {
    "employees": "员工管理",
    "marketing": "营销明细",
    "marketing_report": "营销统计",
    "marketing_overall": "总体营销",
    "marketing_opening": "开口率明细",
    "marketing_opening_report": "开口率报表",
    "old_package_migration": "旧套餐迁转数据",
    "old_package_migration_report": "旧套餐迁转报表",
}


def _load_scope_config(user: dict) -> dict:
    config = user.get("data_scope_config") or {}
    if isinstance(config, str):
        try:
            config = json.loads(config) if config else {}
        except Exception:
            config = {}
    return config if isinstance(config, dict) else {}


def is_all_scope(user: dict, module: str | None = None) -> bool:
    if user.get("is_system") or user.get("role") == "admin":
        return True
    config = _load_scope_config(user)
    if module and config.get(module) in (ALL_SCOPE, DEPT_SCOPE):
        return config[module] == ALL_SCOPE
    return (user.get("data_scope") or ALL_SCOPE) == ALL_SCOPE


def get_user_dept(user: dict) -> str:
    return (user.get("dept") or "").strip()


def get_user_scope_paths(user: dict) -> list[str]:
    paths = user.get("department_group_paths") or []
    if isinstance(paths, str):
        paths = [paths]
    result = []
    for path in paths:
        value = str(path or "").strip()
        if value and value not in result:
            result.append(value)
    if not result:
        legacy = get_user_dept(user)
        if legacy:
            result.append(legacy)
    return result


def _path_filters(paths: list[str], column):
    return [column.like(f"{path}%") for path in paths]


# ── 旧页面固定范围：热线运营组 ──────────────────────────────────────────────

def get_legacy_dept_path() -> str:
    return (settings.LEGACY_SCOPE_DEPT_PATH or "").strip()


def has_legacy_all_scope(user: dict) -> bool:
    return bool(user.get("is_system") or user.get("role") == "admin")


def is_legacy_dept_value(value: str | None, user: dict) -> bool:
    """判断导入行里的部门值是否属于旧页面热线范围。

    兼容完整组织路径和只写末级名称（如“热线运营组”）的历史文件。
    """
    if has_legacy_all_scope(user):
        return True
    text = str(value or "").strip()
    path = get_legacy_dept_path()
    if not text or not path:
        return False
    label = path.split(">>")[-1]
    return text.startswith(path) or text == label or text.startswith(f"{label}>>")


def _legacy_employee_id_select():
    path = get_legacy_dept_path()
    if not path:
        return select(Employee.id).where(false())
    return select(Employee.id).where(Employee.dept.like(f"{path}%"))


def _legacy_employee_no_select():
    path = get_legacy_dept_path()
    if not path:
        return select(Employee.emp_no).where(false())
    return select(Employee.emp_no).where(Employee.dept.like(f"{path}%"))


def apply_legacy_employee_scope(query, user: dict):
    if has_legacy_all_scope(user):
        return query
    return query.filter(Employee.id.in_(_legacy_employee_id_select()))


def apply_legacy_employee_effective_scope(query, user: dict):
    if has_legacy_all_scope(user):
        return query
    path = get_legacy_dept_path()
    if not path:
        return query.filter(false())
    return query.filter(effective_dept_expr().like(f"{path}%"))


def apply_legacy_daily_report_scope(query, user: dict):
    if has_legacy_all_scope(user):
        return query
    return query.filter(DailyReport.emp_id.in_(_legacy_employee_id_select()))


def apply_legacy_schedule_scope(query, user: dict):
    if has_legacy_all_scope(user):
        return query
    return query.filter(Schedule.emp_id.in_(_legacy_employee_id_select()))


def apply_legacy_workload_scope(query, user: dict):
    if has_legacy_all_scope(user):
        return query
    return query.filter(Workload.account.in_(_legacy_employee_no_select()))


def apply_legacy_checkin_scope(query, user: dict):
    if has_legacy_all_scope(user):
        return query
    path = get_legacy_dept_path()
    if not path:
        return query.filter(false())
    return query.filter(or_(
        Checkin.dept.like(f"{path}%"),
        Checkin.emp_no.in_(_legacy_employee_no_select()),
    ))


def _hotline_dept_filter():
    path = get_legacy_dept_path()
    if not path:
        return false()
    return effective_dept_expr().like(f"{path}%")


def apply_hotline_employee_effective_scope(query):
    return query.filter(_hotline_dept_filter())


def apply_hotline_workload_scope(query):
    path = get_legacy_dept_path()
    if not path:
        return query.filter(false())
    emp_nos = select(Employee.emp_no).where(
        effective_dept_expr().like(f"{path}%")
    )
    return query.filter(Workload.account.in_(emp_nos))


def employee_in_hotline_effective_scope(employee: Employee | None) -> bool:
    path = get_legacy_dept_path()
    if not employee or not path:
        return False
    return effective_dept(employee).startswith(path)


def ensure_hotline_employee(employee: Employee | None) -> Employee:
    if not employee or not employee_in_hotline_effective_scope(employee):
        raise HTTPException(status_code=404, detail="员工不存在")
    return employee


def apply_legacy_broadband_scope(query, user: dict):
    if has_legacy_all_scope(user):
        return query
    return query.filter(SeamlessOrder.emp_no.in_(_legacy_employee_no_select()))


def apply_legacy_training_scope(query, user: dict):
    if has_legacy_all_scope(user):
        return query
    return query.filter(TrainingRecord.emp_no.in_(_legacy_employee_no_select()))


def employee_in_legacy_scope(employee: Employee | None, user: dict) -> bool:
    if has_legacy_all_scope(user):
        return True
    if not employee:
        return False
    path = get_legacy_dept_path()
    return bool(path and employee.dept and employee.dept.startswith(path))


def ensure_legacy_employee(employee: Employee | None, user: dict) -> Employee:
    if not employee or not employee_in_legacy_scope(employee, user):
        raise HTTPException(status_code=404, detail="员工不存在")
    return employee


def ensure_legacy_emp_no(db: Session, emp_no: str | None, user: dict) -> Employee:
    if has_legacy_all_scope(user):
        employee = db.query(Employee).filter(Employee.emp_no == emp_no).first()
        if not employee:
            raise HTTPException(status_code=404, detail="员工不存在")
        return employee
    employee = db.query(Employee).filter(Employee.emp_no == emp_no).first()
    return ensure_legacy_employee(employee, user)


def employee_in_scope(employee: Employee, user: dict, module: str = "employees") -> bool:
    if is_all_scope(user, module):
        return True
    paths = get_user_scope_paths(user)
    return bool(
        employee.dept
        and any(employee.dept.startswith(path) for path in paths)
    )


def apply_employee_scope(query, user: dict, module: str = "employees"):
    if is_all_scope(user, module):
        return query
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())
    return query.filter(or_(*_path_filters(paths, Employee.dept)))


def apply_employee_effective_scope(query, user: dict, module: str = "employees"):
    if is_all_scope(user, module):
        return query
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())
    return query.filter(or_(*_path_filters(paths, effective_dept_expr())))


def apply_employee_dept_scope(query, user: dict):
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())
    return query.filter(or_(*_path_filters(paths, Employee.dept)))


def apply_employee_dept_effective_scope(query, user: dict):
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())
    return query.filter(or_(*_path_filters(paths, effective_dept_expr())))


def ensure_dept_in_scope(dept: str | None, user: dict, module: str = "employees") -> str:
    if is_all_scope(user, module):
        return (dept or "").strip()

    paths = get_user_scope_paths(user)
    if not paths:
        raise HTTPException(status_code=403, detail="当前账号未配置所属部门组，无法操作该数据")

    target = (dept or "").strip()
    if not target:
        return paths[0]
    if not any(target.startswith(path) for path in paths):
        raise HTTPException(status_code=403, detail="无权操作其他部门的员工")
    return target


def ensure_employee_in_scope(employee: Employee | None, user: dict, module: str = "employees") -> Employee:
    if not employee or not employee_in_scope(employee, user, module):
        raise HTTPException(status_code=404, detail="员工不存在")
    return employee


def apply_marketing_scope(query, db: Session, user: dict, module: str = "marketing"):
    if is_all_scope(user, module):
        return query
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())

    emp_nos = select(func.upper(Employee.emp_no)).where(
        or_(*_path_filters(paths, Employee.dept))
    )
    return query.filter(func.upper(MarketingDetail.kf_id).in_(emp_nos))


def apply_broadband_marketing_scope(query, db: Session, user: dict, module: str = "marketing_overall"):
    if is_all_scope(user, module):
        return query
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())

    emp_nos = select(func.upper(Employee.emp_no)).where(
        or_(*_path_filters(paths, Employee.dept))
    )
    return query.filter(func.upper(SeamlessOrder.emp_no).in_(emp_nos))


def apply_marketing_opening_scope(query, db: Session, user: dict, module: str = "marketing_opening"):
    if is_all_scope(user, module):
        return query
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())

    emp_nos = select(func.upper(Employee.emp_no)).where(
        or_(*_path_filters(paths, Employee.dept))
    )
    return query.filter(func.upper(MarketingOpeningRecord.emp_no).in_(emp_nos))


def apply_old_package_migration_scope(
    query, db: Session, user: dict, module: str = "old_package_migration"
):
    if is_all_scope(user, module):
        return query
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())

    emp_nos = select(func.upper(Employee.emp_no)).where(
        or_(*_path_filters(paths, Employee.dept))
    )
    return query.filter(func.upper(OldPackageMigrationRecord.user_code).in_(emp_nos))


def is_all_employee_write_scope(user: dict) -> bool:
    if user.get("is_system") or user.get("role") == "admin":
        return True
    return (user.get("employee_write_scope") or DEPT_SCOPE) == ALL_SCOPE


def employee_writable(employee: Employee, user: dict) -> bool:
    if is_all_employee_write_scope(user):
        return True
    paths = get_user_scope_paths(user)
    return bool(
        employee.dept
        and any(employee.dept.startswith(path) for path in paths)
    )


def apply_employee_write_scope(query, user: dict):
    if is_all_employee_write_scope(user):
        return query
    paths = get_user_scope_paths(user)
    if not paths:
        return query.filter(false())
    return query.filter(or_(*_path_filters(paths, Employee.dept)))


def ensure_dept_writable(dept: str | None, user: dict) -> str:
    if is_all_employee_write_scope(user):
        return (dept or "").strip()

    paths = get_user_scope_paths(user)
    if not paths:
        raise HTTPException(status_code=403, detail="当前账号未配置所属部门组，无法维护员工")

    target = (dept or "").strip()
    if not target:
        return paths[0]
    if not any(target.startswith(path) for path in paths):
        raise HTTPException(status_code=403, detail="无权修改其他部门的员工")
    return target


def ensure_employee_writable(employee: Employee | None, user: dict) -> Employee:
    if not employee or not employee_writable(employee, user):
        raise HTTPException(status_code=404, detail="员工不存在")
    return employee


def require_all_scope(user: dict, detail: str = "仅全部数据权限的账号可执行该操作", module: str | None = None):
    if not is_all_scope(user, module):
        raise HTTPException(status_code=403, detail=detail)

def build_department_group_context(db: Session, active_only: bool = True):
    """返回启用部门组名称及 dept -> 部门组名称解析器。

    同一部门命中多个路径时，按最长路径优先；路径相同时按部门组 id 稳定排序。
    """
    query = db.query(
        DepartmentGroupPath.path,
        DepartmentGroup.name,
        DepartmentGroup.id,
    ).join(DepartmentGroup, DepartmentGroup.id == DepartmentGroupPath.group_id)
    if active_only:
        query = query.filter(DepartmentGroup.is_active.is_(True))
    entries = query.all()
    entries.sort(key=lambda item: (-len((item[0] or "").strip()), item[2]))
    paths = [
        ((path or "").strip(), name)
        for path, name, _ in entries
        if (path or "").strip() and name
    ]
    names = sorted({name for _, name in paths})

    def resolve(dept: str | None) -> str:
        target = (dept or "").strip()
        if not target:
            return ""
        for path, name in paths:
            if target.startswith(path):
                return name
        return ""

    return names, resolve
