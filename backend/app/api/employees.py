from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional
from datetime import date
import pandas as pd
import io
import csv
from app.models.database import get_db
from app.models.employee import Employee
from app.models.schedule import Schedule
from app.models.checkin import Checkin
from app.models.daily_report import DailyReport
from app.models.monthly_report import MonthlyReport
from app.schemas.employee import (
    EmployeeCreate, EmployeeUpdate, EmployeeResponse,
    EmployeeListResponse
)
from app.core.security import get_current_user, require_any_permission, require_permission
from app.core.data_scope import (
    apply_employee_dept_effective_scope, apply_employee_dept_scope,
    apply_employee_effective_scope, apply_employee_scope, apply_employee_write_scope,
    apply_hotline_employee_effective_scope,
    apply_legacy_employee_effective_scope, apply_legacy_employee_scope,
    build_department_group_context,
    employee_writable, ensure_dept_writable, ensure_employee_writable,
    get_user_scope_paths, is_all_employee_write_scope, is_all_scope,
)
from app.core.team_identity import (
    build_team_leader_map,
    effective_dept,
    effective_dept_expr,
    effective_team,
    effective_team_expr,
)
from app.utils.logger import log_operation

router = APIRouter(prefix="/api/employees", tags=["员工管理"])

TEAM_LOOKUP_PERMISSIONS = [
    "employees.view",
    "workload_report.view",
    "checkin_report.view",
    "reports.view",
    "schedules.view",
]


def _ensure_assign_dept_writable(value: Optional[str], current_user: dict) -> Optional[str]:
    target = (value or "").strip()
    if not target:
        return None
    if is_all_employee_write_scope(current_user):
        return target
    paths = get_user_scope_paths(current_user)
    if not paths:
        raise HTTPException(status_code=403, detail="当前账号未配置所属部门组，无法维护员工")
    if not any(target.startswith(path) for path in paths):
        raise HTTPException(status_code=403, detail="无权将员工归属到其他部门")
    return target


def _apply_read_scope(query, current_user: dict, scope: Optional[str]):
    requested = (scope or "").strip().lower()
    if requested == "all":
        if not is_all_scope(current_user, "employees"):
            raise HTTPException(status_code=403, detail="无权查看全部部门员工")
        return query
    if requested == "hotline":
        return apply_hotline_employee_effective_scope(query)
    if requested == "legacy":
        return apply_legacy_employee_scope(query, current_user)
    if requested == "dept":
        return apply_employee_dept_scope(query, current_user)
    return apply_employee_scope(query, current_user, "employees")


@router.get("", response_model=EmployeeListResponse)
def get_employees(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=10000),
    team: Optional[str] = None,
    dept: Optional[str] = None,
    status: Optional[str] = None,
    role: Optional[str] = None,
    search: Optional[str] = None,
    scope: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.view")
    query = _apply_read_scope(db.query(Employee), current_user, scope)
    if team:
        query = query.filter(Employee.team == team)
    if dept:
        query = query.filter(Employee.dept == dept)
    if role:
        query = query.filter(Employee.role == role)
    if status:
        query = query.filter(Employee.status == status)
    if search:
        query = query.filter(
            (Employee.name.like(f"%{search}%")) |
            (Employee.emp_no.like(f"%{search}%"))
        )

    total = query.count()
    items = query.order_by(Employee.id.desc()).offset((page-1)*limit).limit(limit).all()
    return EmployeeListResponse(
        items=[EmployeeResponse.model_validate(e) for e in items],
        total=total
    )


@router.post("", response_model=dict)
def create_employee(
    employee: EmployeeCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.create")
    existing = db.query(Employee).filter(Employee.emp_no == employee.emp_no).first()
    if existing:
        raise HTTPException(status_code=400, detail="工号已存在")

    data = employee.model_dump()
    data["dept"] = ensure_dept_writable(data.get("dept"), current_user)
    if "assign_dept" in data:
        data["assign_dept"] = _ensure_assign_dept_writable(data.get("assign_dept"), current_user)
    db_employee = Employee(**data, created_by=current_user["id"])
    db.add(db_employee)
    db.commit()
    db.refresh(db_employee)
    log_operation(db, current_user["id"], "create_employee", "employees", db_employee.id, {"emp_no": employee.emp_no, "name": employee.name})
    return {"id": db_employee.id}


@router.put("/{employee_id}", response_model=dict)
def update_employee(
    employee_id: int,
    employee: EmployeeUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.edit")
    db_employee = ensure_employee_writable(
        db.query(Employee).filter(Employee.id == employee_id).first(), current_user
    )

    old_emp_no = None
    if employee.emp_no is not None and employee.emp_no != db_employee.emp_no:
        existing = db.query(Employee).filter(
            Employee.emp_no == employee.emp_no,
            Employee.id != employee_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="工号已存在")
        old_emp_no = db_employee.emp_no

    update_data = employee.model_dump(exclude_unset=True)
    if "dept" in update_data:
        update_data["dept"] = ensure_dept_writable(update_data["dept"], current_user)
    if "assign_dept" in update_data:
        update_data["assign_dept"] = _ensure_assign_dept_writable(update_data["assign_dept"], current_user)
    for key, value in update_data.items():
        setattr(db_employee, key, value)
    db.commit()

    if old_emp_no:
        db.query(Checkin).filter(Checkin.emp_no == old_emp_no).update(
            {"emp_no": employee.emp_no}, synchronize_session=False
        )
        db.commit()

    return {"id": db_employee.id}


@router.delete("/{employee_id}", response_model=dict)
def delete_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.delete")
    db_employee = ensure_employee_writable(
        db.query(Employee).filter(Employee.id == employee_id).first(), current_user
    )

    db_employee.status = "离职"
    db_employee.deleted_at = func.now()
    db.commit()
    log_operation(db, current_user["id"], "delete_employee", "employees", employee_id, {"emp_no": db_employee.emp_no, "name": db_employee.name})
    return {"message": "删除成功"}


@router.put("/{employee_id}/restore", response_model=dict)
def restore_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.restore")
    db_employee = ensure_employee_writable(
        db.query(Employee).filter(Employee.id == employee_id).first(), current_user
    )
    if db_employee.status != "离职":
        raise HTTPException(status_code=400, detail="员工状态不为离职，无需恢复")

    db_employee.status = "在职"
    db_employee.deleted_at = None
    db.commit()
    log_operation(db, current_user["id"], "restore_employee", "employees", employee_id, {"emp_no": db_employee.emp_no, "name": db_employee.name})
    return {"message": "恢复成功"}


@router.delete("/{employee_id}/hard-delete", response_model=dict)
def hard_delete_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.delete")
    db_employee = ensure_employee_writable(
        db.query(Employee).filter(Employee.id == employee_id).first(), current_user
    )

    db.query(MonthlyReport).filter(MonthlyReport.emp_id == employee_id).delete()
    db.query(DailyReport).filter(DailyReport.emp_id == employee_id).delete()
    db.query(Schedule).filter(Schedule.emp_id == employee_id).delete()
    db.delete(db_employee)
    db.commit()
    log_operation(db, current_user["id"], "hard_delete_employee", "employees", employee_id, {"emp_no": db_employee.emp_no, "name": db_employee.name})
    return {"message": "已彻底删除"}


@router.post("/batch-restore", response_model=dict)
def batch_restore_employees(
    ids: list[int],
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.restore")
    scoped = apply_employee_write_scope(db.query(Employee), current_user)
    allowed_ids = [row[0] for row in scoped.filter(Employee.id.in_(ids)).with_entities(Employee.id).all()]
    count = db.query(Employee).filter(
        Employee.id.in_(allowed_ids),
        Employee.status == "离职"
    ).update({"status": "在职", "deleted_at": None}, synchronize_session=False)
    db.commit()
    log_operation(db, current_user["id"], "batch_restore_employees", "employees", None, {"ids": ids, "count": count})
    return {"message": f"成功恢复{count}名员工", "count": count}


@router.post("/batch-hard-delete", response_model=dict)
def batch_hard_delete_employees(
    ids: list[int],
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.delete")
    scoped = apply_employee_write_scope(db.query(Employee), current_user)
    allowed_ids = [row[0] for row in scoped.filter(Employee.id.in_(ids)).with_entities(Employee.id).all()]
    db.query(MonthlyReport).filter(MonthlyReport.emp_id.in_(allowed_ids)).delete(synchronize_session=False)
    db.query(DailyReport).filter(DailyReport.emp_id.in_(allowed_ids)).delete(synchronize_session=False)
    db.query(Schedule).filter(Schedule.emp_id.in_(allowed_ids)).delete(synchronize_session=False)
    count = db.query(Employee).filter(Employee.id.in_(allowed_ids)).delete(synchronize_session=False)
    db.commit()
    log_operation(db, current_user["id"], "batch_hard_delete_employees", "employees", None, {"ids": ids, "count": count})
    return {"message": f"已彻底删除{count}名员工", "count": count}


@router.get("/departments", response_model=list)
def get_departments(
    scope: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.view")
    results = _apply_read_scope(
        db.query(Employee.dept, func.count(Employee.id)).filter(Employee.status == "在职"),
        current_user,
        scope,
    ).group_by(Employee.dept).all()
    return [{"dept": r[0] or "未设置", "count": r[1]} for r in results if r[0]]


@router.get("/teams", response_model=list)
def get_teams(
    scope: Optional[str] = None,
    include_dept: bool = False,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_any_permission(current_user, TEAM_LOOKUP_PERMISSIONS)
    dept_expr = effective_dept_expr()
    team_expr = effective_team_expr("")
    if include_dept:
        _, resolve_dept_group = build_department_group_context(db)
        results = _apply_read_scope(
            db.query(dept_expr, team_expr, func.count(Employee.id)).filter(Employee.status == "在职"),
            current_user,
            scope,
        ).group_by(dept_expr, team_expr).all()
        return [
            {"dept": r[0] or "", "dept_group": resolve_dept_group(r[0]), "team": r[1], "count": r[2]}
            for r in results
            if r[1]
        ]
    results = _apply_read_scope(
        db.query(team_expr, func.count(Employee.id)).filter(Employee.status == "在职"),
        current_user,
        scope,
    ).group_by(team_expr).all()
    return [{"team": r[0], "count": r[1]} for r in results if r[0]]


def _apply_leader_read_scope(query, current_user: dict, scope: Optional[str]):
    requested = (scope or "").strip().lower()
    if requested == "all":
        if not is_all_scope(current_user, "employees"):
            raise HTTPException(status_code=403, detail="无权查看全部部门员工")
        return query
    if requested == "hotline":
        return apply_hotline_employee_effective_scope(query)
    if requested == "legacy":
        return apply_legacy_employee_effective_scope(query, current_user)
    if requested == "dept":
        return apply_employee_dept_effective_scope(query, current_user)
    return apply_employee_effective_scope(query, current_user, "employees")


@router.get("/leaders", response_model=list)
def get_team_leaders(
    scope: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_any_permission(current_user, TEAM_LOOKUP_PERMISSIONS)
    employees = _apply_leader_read_scope(
        db.query(Employee).filter(
            Employee.role == "组长",
            Employee.status == "在职",
        ),
        current_user,
        scope,
    ).all()
    return [
        {"dept": dept, "team": team, "leader": leader}
        for (dept, team), leader in sorted(build_team_leader_map(employees).items())
    ]


@router.get("/roles", response_model=list)
def get_roles(
    scope: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.view")
    results = _apply_read_scope(
        db.query(Employee.role, func.count(Employee.id)).filter(Employee.status == "在职"),
        current_user,
        scope,
    ).group_by(Employee.role).all()
    return [{"role": r[0], "count": r[1]} for r in results if r[0]]


@router.post("/import", response_model=dict)
def import_employees(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """导入员工信息Excel"""
    require_permission(current_user, "employees.upload")
    contents = file.file.read()
    try:
        xlsx = pd.ExcelFile(io.BytesIO(contents))
        df = pd.read_excel(xlsx, sheet_name=0)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"无法解析Excel文件: {str(e)}")
    
    cols = df.columns.tolist()
    required_cols = ['工号', '姓名']
    for col in required_cols:
        if col not in cols:
            raise HTTPException(status_code=400, detail=f"缺少必需列: {col}")
    
    created = 0
    updated = 0
    skipped = 0
    errors = []
    write_all = is_all_employee_write_scope(current_user)
    scope_paths = [] if write_all else get_user_scope_paths(current_user)
    if not write_all and not scope_paths:
        raise HTTPException(status_code=403, detail="当前账号未配置所属部门组，无法导入员工")

    for idx, row in df.iterrows():
        emp_no = str(row.get('工号', '')).strip()
        name = str(row.get('姓名', '')).strip()
        
        if not emp_no or not name or emp_no == 'nan':
            skipped += 1
            continue

        row_dept = str(row.get('部门', '')).strip() if pd.notna(row.get('部门')) else ''
        row_assign_dept = str(row.get('归属部门', '')).strip() if pd.notna(row.get('归属部门')) else None
        row_assign_team = str(row.get('归属班组', '')).strip() if pd.notna(row.get('归属班组')) else None
        has_assign_dept = '归属部门' in cols
        has_assign_team = '归属班组' in cols
        if scope_paths:
            if row_dept and not any(row_dept.startswith(path) for path in scope_paths):
                skipped += 1
                errors.append(f"第{idx + 2}行: 无权导入其他部门员工")
                continue
            if row_assign_dept and not any(row_assign_dept.startswith(path) for path in scope_paths):
                skipped += 1
                errors.append(f"第{idx + 2}行: 无权将员工归属到其他部门")
                continue
            target_dept = row_dept or scope_paths[0]
        else:
            target_dept = row_dept
        
        def _parse_hire_date(row):
            raw = row.get('入职日期')
            if pd.notna(raw):
                try:
                    return pd.to_datetime(raw).date()
                except (ValueError, TypeError):
                    return None
            return None
        
        hire_date = _parse_hire_date(row)
        
        existing = db.query(Employee).filter(Employee.emp_no == emp_no).first()
        if existing:
            if scope_paths and not employee_writable(existing, current_user):
                skipped += 1
                errors.append(f"第{idx + 2}行: 工号'{emp_no}'属于其他部门，已跳过")
                continue
            existing.name = name
            existing.team = str(row.get('班组', existing.team or '')).strip() if pd.notna(row.get('班组')) else existing.team
            if target_dept:
                existing.dept = target_dept
            existing.role = str(row.get('岗位', existing.role or '')).strip() if pd.notna(row.get('岗位')) else existing.role
            if has_assign_dept:
                existing.assign_dept = row_assign_dept or None
            if has_assign_team:
                existing.assign_team = row_assign_team or None
            if pd.notna(row.get('状态')):
                existing.status = str(row.get('状态', '在职')).strip()
            if hire_date is not None:
                existing.hire_date = hire_date
            updated += 1
        else:
            emp = Employee(
                emp_no=emp_no,
                name=name,
                team=str(row.get('班组', '')).strip() if pd.notna(row.get('班组')) else '',
                dept=target_dept or '客服中心',
                assign_dept=row_assign_dept or None if has_assign_dept else None,
                assign_team=row_assign_team or None if has_assign_team else None,
                role=str(row.get('岗位', '组员')).strip() if pd.notna(row.get('岗位')) else '组员',
                status=str(row.get('状态', '在职')).strip() if pd.notna(row.get('状态')) else '在职',
                hire_date=hire_date,
                created_by=current_user["id"]
            )
            db.add(emp)
            created += 1
    
    db.commit()
    log_operation(db, current_user["id"], "import_employees", "employees", None, {"created": created, "updated": updated, "skipped": skipped})
    return {
        "message": "导入完成",
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
    }


@router.get("/export")
def export_employees(
    team: Optional[str] = None,
    dept: Optional[str] = None,
    status: Optional[str] = None,
    scope: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    require_permission(current_user, "employees.export")
    query = _apply_read_scope(db.query(Employee), current_user, scope)
    if team:
        query = query.filter(Employee.team == team)
    if dept:
        query = query.filter(Employee.dept == dept)
    if status:
        query = query.filter(Employee.status == status)

    items = query.order_by(Employee.emp_no).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["工号", "姓名", "班组", "部门", "归属部门", "归属班组", "岗位", "状态", "入职日期"])
    for emp in items:
        hire_date_str = emp.hire_date.isoformat() if emp.hire_date else ""
        writer.writerow([emp.emp_no, emp.name, emp.team, emp.dept or "", emp.assign_dept or "", emp.assign_team or "", emp.role, emp.status, hire_date_str])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=employees.csv"}
    )