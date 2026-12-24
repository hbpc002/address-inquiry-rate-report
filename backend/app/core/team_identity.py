from typing import Optional, Tuple

from sqlalchemy import func

from app.models.employee import Employee

UNASSIGNED_TEAM = "未匹配班组"


def effective_dept(emp: Optional[Employee]) -> str:
    if not emp:
        return ""
    assigned = (emp.assign_dept or "").strip()
    if assigned:
        return assigned
    return (emp.dept or "").strip()


def effective_team(emp: Optional[Employee]) -> str:
    if not emp:
        return UNASSIGNED_TEAM
    assigned = (emp.assign_team or "").strip()
    if assigned:
        return assigned
    return (emp.team or "").strip() or UNASSIGNED_TEAM


def effective_dept_expr():
    return func.coalesce(
        func.nullif(func.trim(Employee.assign_dept), ""),
        func.trim(Employee.dept),
        "",
    )


def effective_team_expr(default: str = UNASSIGNED_TEAM):
    return func.coalesce(
        func.nullif(func.trim(Employee.assign_team), ""),
        func.nullif(func.trim(Employee.team), ""),
        default,
    )
