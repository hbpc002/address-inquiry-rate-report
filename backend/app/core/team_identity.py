from typing import Iterable, Optional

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


def build_team_leader_map(employees: Iterable[Optional[Employee]]) -> dict[tuple[str, str], str]:
    names: dict[tuple[str, str], set[str]] = {}
    for emp in employees:
        if not emp or emp.role != "组长" or emp.status != "在职":
            continue
        if not (emp.assign_team or emp.team or "").strip() or not emp.name:
            continue
        key = (effective_dept(emp), effective_team(emp))
        names.setdefault(key, set()).add(emp.name)
    return {key: "、".join(sorted(values)) for key, values in names.items()}


def effective_team_expr(default: str = UNASSIGNED_TEAM):
    return func.coalesce(
        func.nullif(func.trim(Employee.assign_team), ""),
        func.nullif(func.trim(Employee.team), ""),
        default,
    )
