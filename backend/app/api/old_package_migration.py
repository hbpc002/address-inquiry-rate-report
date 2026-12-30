import csv
import io
import re
import uuid
from calendar import monthrange
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.data_scope import (
    apply_old_package_migration_scope,
    build_department_group_context,
    get_user_scope_paths,
    is_all_scope,
    require_all_scope,
)
from app.core.security import get_current_user, require_permission
from app.core.team_identity import (
    build_team_leader_map,
    effective_dept,
    effective_team,
)
from app.models.database import get_db
from app.models.department_group import DepartmentGroup, DepartmentGroupPath
from app.models.employee import Employee
from app.models.old_package_migration import OldPackageMigrationRecord
from app.utils.logger import log_operation

router = APIRouter(prefix="/api/old-package-migrations", tags=["旧套餐迁转"])

UNASSIGNED_EMP = "未匹配工号"
UNASSIGNED_TEAM = "未匹配班组"
DIRECTIONS = ["呼入", "呼出", "呼出失败", "呼入失败"]
DIRECTION_CODE_MAP = {
    "01": "呼入",
    "1": "呼入",
    "02": "呼出",
    "2": "呼出",
    "03": "呼出失败",
    "3": "呼出失败",
    "04": "呼入失败",
    "4": "呼入失败",
}

FIELD_ALIASES = {
    "contact_id": ("CONTACT_ID", "接触ID", "接触id", "接触记录号", "接触记录ID"),
    "month_id": ("MONTH_ID", "月份", "月ID", "数据月份"),
    "day_id": ("DAY_ID", "日期（日）", "日期(日)", "日", "两位日"),
    "code_contact_direction": (
        "CODE_CONTACT_DIRECTION",
        "呼入呼出标识",
        "呼叫方向",
        "方向",
    ),
    "user_code": ("USER_CODE", "客服工号", "坐席工号", "员工工号", "工号"),
    "create_name": ("CREATE_NAME", "员工姓名", "坐席姓名", "姓名"),
    "service_no": ("SERVICE_NO", "业务号码", "用户号码"),
    "hit_user_info": ("hit_user_info", "用户标签表命中标记", "用户标签表命中", "宽表命中标记", "宽表命中"),
    "hit_old_product": ("hit_old_product", "旧产品命中标记", "旧产品命中"),
    "hit_xs": ("hit_xs", "直办表命中标记", "直办表命中", "直办命中"),
    "old_product_id": ("old_product_id", "旧产品ID", "旧产品id"),
    "old_product_name": ("old_product_name", "旧产品名称"),
    "new_product_id": ("new_product_id", "新产品ID", "新产品id"),
    "new_product_name": ("new_product_name", "新产品名称"),
}
REQUIRED_FIELDS = {"contact_id", "month_id", "day_id"}

DETAIL_FILTER_KEYS = (
    "batch",
    "user_code",
    "name",
    "team",
    "class_name",
    "department_group",
    "dept",
    "direction",
    "old_product_id",
    "old_product_name",
    "new_product_id",
    "new_product_name",
    "service_no",
    "hit_user_info",
    "hit_old_product",
    "hit_xs",
)


def _norm_label(value: Any) -> str:
    text = str(value or "").replace("\ufeff", "").strip().lower()
    return re.sub(r"[\s_\-]+", "", text)


ALIAS_LOOKUP = {
    _norm_label(alias): field
    for field, aliases in FIELD_ALIASES.items()
    for alias in aliases
}


def _text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("\ufeff", "").strip()
    if text.lower() in {"nan", "none", "null", "nat"}:
        return ""
    if re.fullmatch(r"-?\d+\.0+", text):
        return text.split(".")[0]
    return text


def _cell(values: List[Any], mapping: Dict[str, int], field: str) -> str:
    idx = mapping.get(field)
    if idx is None or idx >= len(values):
        return ""
    return _text(values[idx])


def _decode_csv(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise HTTPException(status_code=400, detail="无法解析CSV文件编码，请使用UTF-8或GBK")


def _read_csv(content: bytes) -> Tuple[List[List[str]], Dict[str, int]]:
    text = _decode_csv(content)
    if not text.strip():
        raise HTTPException(status_code=400, detail="文件为空")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        raise HTTPException(status_code=400, detail="文件为空")

    best_idx = -1
    best_fields = set()
    best_mapping: Dict[str, int] = {}
    for idx, row in enumerate(rows[:10]):
        fields = set()
        mapping: Dict[str, int] = {}
        for col_idx, value in enumerate(row):
            field = ALIAS_LOOKUP.get(_norm_label(value))
            if field and field not in fields:
                fields.add(field)
                mapping[field] = col_idx
        if len(fields) > len(best_fields):
            best_idx, best_fields, best_mapping = idx, fields, mapping

    missing = REQUIRED_FIELDS - best_fields
    if missing:
        raise HTTPException(
            status_code=400,
            detail="未识别到有效的旧套餐迁转CSV表头，需包含：CONTACT_ID、MONTH_ID、DAY_ID",
        )
    return rows[best_idx + 1 :], best_mapping


def _parse_period(month_value: Any, day_value: Any) -> Optional[date]:
    month_text = (re.sub(r"\D", "", _text(month_value)) or "")
    if len(month_text) != 6:
        return None
    year, month = int(month_text[:4]), int(month_text[4:])
    day_text = (_text(day_value) or "").strip()
    if re.fullmatch(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", day_text):
        try:
            return datetime.strptime(day_text.replace("/", "-"), "%Y-%m-%d").date()
        except ValueError:
            return None
    day_digits = re.sub(r"\D", "", day_text)
    if not day_digits:
        return None
    day = int(day_digits[-2:]) if len(day_digits) > 2 else int(day_digits)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _norm_direction(value: Any) -> str:
    text = _text(value)
    if not text:
        return ""
    if text in DIRECTIONS:
        return text
    digits = re.sub(r"\D", "", text)
    if digits:
        return DIRECTION_CODE_MAP.get(digits, text)
    return text


def _is_flag(value: Any) -> bool:
    text = _text(value).strip().lower()
    if text in {"1", "true", "是", "y", "yes", "命中"}:
        return True
    try:
        return float(text) != 0 if text else False
    except ValueError:
        return False


def _flag_filter(value: Optional[str]) -> Optional[bool]:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip().lower()
    if text in {"1", "是", "true", "yes", "命中"}:
        return True
    if text in {"0", "否", "false", "no", "未命中"}:
        return False
    return None


def _parse_csv_records(content: bytes) -> Tuple[List[Dict[str, Any]], int]:
    rows, mapping = _read_csv(content)
    records: Dict[Tuple[date, str], Dict[str, Any]] = {}
    skipped = 0
    for values in rows:
        if not any(_text(value) for value in values):
            continue
        contact_id = _cell(values, mapping, "contact_id")
        record_date = _parse_period(
            _cell(values, mapping, "month_id"), _cell(values, mapping, "day_id")
        )
        if not contact_id or record_date is None:
            skipped += 1
            continue
        flags = {
            "hit_user_info": _is_flag(_cell(values, mapping, "hit_user_info")),
            "hit_old_product": _is_flag(_cell(values, mapping, "hit_old_product")),
            "hit_xs": _is_flag(_cell(values, mapping, "hit_xs")),
        }
        row = {
            "contact_id": contact_id,
            "record_date": record_date,
            "month_id": record_date.strftime("%Y%m"),
            "day_id": record_date.strftime("%d"),
            "code_contact_direction": _norm_direction(
                _cell(values, mapping, "code_contact_direction")
            ),
            "user_code": _cell(values, mapping, "user_code"),
            "create_name": _cell(values, mapping, "create_name"),
            "service_no": _cell(values, mapping, "service_no"),
            **flags,
            "old_product_id": _cell(values, mapping, "old_product_id"),
            "old_product_name": _cell(values, mapping, "old_product_name"),
            "new_product_id": _cell(values, mapping, "new_product_id"),
            "new_product_name": _cell(values, mapping, "new_product_name"),
        }
        key = (record_date, contact_id)
        existing = records.get(key)
        if existing is None:
            records[key] = row
            continue
        skipped += 1
        for field in ("hit_user_info", "hit_old_product", "hit_xs"):
            existing[field] = bool(existing[field] or row[field])
        for field in (
            "code_contact_direction",
            "user_code",
            "create_name",
            "service_no",
            "old_product_id",
            "old_product_name",
            "new_product_id",
            "new_product_name",
        ):
            if not existing.get(field) and row.get(field):
                existing[field] = row[field]
    return list(records.values()), skipped


def _date_param(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式无效，应为 YYYY-MM-DD")


def _resolve_range(
    year_month: Optional[str], start_date: Optional[str], end_date: Optional[str]
) -> Tuple[date, date]:
    if year_month:
        try:
            start = datetime.strptime(f"{year_month}-01", "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="月份格式无效，应为 YYYY-MM")
        if year_month == datetime.now().strftime("%Y-%m"):
            end = datetime.now().date()
        else:
            next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
            end = next_month - timedelta(days=1)
    elif start_date and end_date:
        start = _date_param(start_date)
        end = _date_param(end_date)
    elif start_date:
        start = end = _date_param(start_date)
    elif end_date:
        start = end = _date_param(end_date)
    else:
        now = datetime.now()
        _, last_day = monthrange(now.year, now.month)
        start = date(now.year, now.month, 1)
        end = date(now.year, now.month, last_day)
    if start > end:
        raise HTTPException(status_code=400, detail="开始日期不能晚于结束日期")
    return start, end


def _norm_emp_no(value: Any) -> str:
    return str(value or "").strip().upper()


def _emp_map(db: Session) -> Dict[str, Employee]:
    result: Dict[str, Employee] = {}
    for emp in db.query(Employee).all():
        key = _norm_emp_no(emp.emp_no)
        if key:
            result.setdefault(key, emp)
    return result


def _extract_class(team: Optional[str]) -> str:
    match = re.match(r"^(.+?)[\d]+组$", (team or "").strip())
    return match.group(1) if match else (team or "").strip()


def _record_meta(record: OldPackageMigrationRecord, emp: Optional[Employee]) -> Dict[str, str]:
    dept = effective_dept(emp) if emp else ""
    team = effective_team(emp) if emp else UNASSIGNED_TEAM
    if emp:
        name = emp.name or record.create_name or ""
    else:
        name = record.create_name or ""
    return {
        "name": name,
        "team": team,
        "dept": dept,
        "class_name": _extract_class(team),
    }


def _serialize_record(
    record: OldPackageMigrationRecord,
    emp: Optional[Employee],
    resolve_group,
    leader_map: Dict[Tuple[str, str], str],
) -> Dict[str, Any]:
    meta = _record_meta(record, emp)
    return {
        "id": record.id,
        "contact_id": record.contact_id,
        "record_date": record.record_date.isoformat() if record.record_date else None,
        "month_id": record.month_id or "",
        "day_id": record.day_id or "",
        "code_contact_direction": record.code_contact_direction or "",
        "user_code": record.user_code or "",
        "create_name": record.create_name or "",
        "name": meta["name"],
        "team": meta["team"],
        "dept": meta["dept"],
        "dept_group": resolve_group(meta["dept"]),
        "class_name": meta["class_name"],
        "leader": leader_map.get((meta["dept"], meta["team"]), ""),
        "service_no": record.service_no or "",
        "hit_user_info": 1 if record.hit_user_info else 0,
        "hit_old_product": 1 if record.hit_old_product else 0,
        "hit_xs": 1 if record.hit_xs else 0,
        "old_product_id": record.old_product_id or "",
        "old_product_name": record.old_product_name or "",
        "new_product_id": record.new_product_id or "",
        "new_product_name": record.new_product_name or "",
        "import_batch": record.import_batch or "",
    }


def _base_query(db: Session, current_user: dict, module: str):
    return apply_old_package_migration_scope(
        db.query(OldPackageMigrationRecord), db, current_user, module
    )


def _load_records(
    db: Session,
    current_user: dict,
    module: str,
    start: Optional[date],
    end: Optional[date],
    batch: Optional[str] = None,
    user_code: Optional[str] = None,
    direction: Optional[str] = None,
    old_product_id: Optional[str] = None,
    old_product_name: Optional[str] = None,
    new_product_id: Optional[str] = None,
    new_product_name: Optional[str] = None,
    service_no: Optional[str] = None,
    hit_user_info: Optional[str] = None,
    hit_old_product: Optional[str] = None,
    hit_xs: Optional[str] = None,
    ordered: bool = True,
) -> List[OldPackageMigrationRecord]:
    query = _base_query(db, current_user, module)
    if start:
        query = query.filter(OldPackageMigrationRecord.record_date >= start)
    if end:
        query = query.filter(OldPackageMigrationRecord.record_date <= end)
    if batch:
        query = query.filter(OldPackageMigrationRecord.import_batch == batch)
    if user_code:
        query = query.filter(OldPackageMigrationRecord.user_code.ilike(f"%{user_code}%"))
    if direction:
        query = query.filter(OldPackageMigrationRecord.code_contact_direction == direction)
    if old_product_id:
        query = query.filter(OldPackageMigrationRecord.old_product_id.ilike(f"%{old_product_id}%"))
    if old_product_name:
        query = query.filter(OldPackageMigrationRecord.old_product_name.ilike(f"%{old_product_name}%"))
    if new_product_id:
        query = query.filter(OldPackageMigrationRecord.new_product_id.ilike(f"%{new_product_id}%"))
    if new_product_name:
        query = query.filter(OldPackageMigrationRecord.new_product_name.ilike(f"%{new_product_name}%"))
    if service_no:
        query = query.filter(OldPackageMigrationRecord.service_no.ilike(f"%{service_no}%"))
    for field, value in (
        (OldPackageMigrationRecord.hit_user_info, hit_user_info),
        (OldPackageMigrationRecord.hit_old_product, hit_old_product),
        (OldPackageMigrationRecord.hit_xs, hit_xs),
    ):
        flag = _flag_filter(value)
        if flag is not None:
            query = query.filter(field.is_(flag))
    if not ordered:
        return query.all()
    return query.order_by(
        OldPackageMigrationRecord.record_date.desc(),
        OldPackageMigrationRecord.id.desc(),
    ).all()


def _matches_employee_filters(
    record: OldPackageMigrationRecord,
    emp: Optional[Employee],
    meta: Dict[str, str],
    filters: Dict[str, Any],
    resolve_group,
) -> bool:
    dept = (filters.get("dept") or "").strip()
    if dept and meta["dept"] != dept:
        return False
    department_group = (filters.get("department_group") or "").strip()
    if department_group and resolve_group(meta["dept"]) != department_group:
        return False
    team = (filters.get("team") or "").strip()
    if team and meta["team"] != team:
        return False
    class_name = (filters.get("class_name") or "").strip()
    if class_name and meta["class_name"] != class_name:
        return False
    name = (filters.get("name") or "").strip().lower()
    if name:
        haystack = f"{meta['name']} {record.create_name or ''}".lower()
        if name not in haystack:
            return False
    return True


def _filtered_rows(
    db: Session,
    current_user: dict,
    module: str,
    start: Optional[date],
    end: Optional[date],
    filters: Dict[str, Any],
):
    records = _load_records(
        db,
        current_user,
        module,
        start,
        end,
        batch=filters.get("batch"),
        user_code=filters.get("user_code"),
        direction=filters.get("direction"),
        old_product_id=filters.get("old_product_id"),
        old_product_name=filters.get("old_product_name"),
        new_product_id=filters.get("new_product_id"),
        new_product_name=filters.get("new_product_name"),
        service_no=filters.get("service_no"),
        hit_user_info=filters.get("hit_user_info"),
        hit_old_product=filters.get("hit_old_product"),
        hit_xs=filters.get("hit_xs"),
    )
    emps = _emp_map(db)
    _, resolve_group = build_department_group_context(db)
    leader_map = build_team_leader_map(emps.values())
    rows = []
    for record in records:
        emp = emps.get(_norm_emp_no(record.user_code))
        meta = _record_meta(record, emp)
        if not _matches_employee_filters(record, emp, meta, filters, resolve_group):
            continue
        rows.append((record, emp, meta))
    return rows, emps, resolve_group, leader_map


@router.post("/import", response_model=dict)
def import_old_package_migrations(
    file: UploadFile = File(...),
    force: bool = Form(False),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration.upload")
    content = file.file.read()
    records, skipped = _parse_csv_records(content)
    if not records:
        raise HTTPException(status_code=400, detail="未解析到有效的旧套餐迁转数据")

    batch = uuid.uuid4().hex[:8]
    dates = sorted({record["record_date"] for record in records})
    incoming_counts: Dict[date, int] = {}
    for record in records:
        incoming_counts[record["record_date"]] = incoming_counts.get(record["record_date"], 0) + 1
    existing_counts = dict(
        db.query(OldPackageMigrationRecord.record_date, func.count(OldPackageMigrationRecord.id))
        .filter(OldPackageMigrationRecord.record_date.in_(dates))
        .group_by(OldPackageMigrationRecord.record_date)
        .all()
    )
    conflicts = []
    for key in dates:
        existing = int(existing_counts.get(key, 0) or 0)
        incoming = int(incoming_counts.get(key, 0) or 0)
        if existing > incoming:
            conflicts.append(
                {"date": key.isoformat(), "existing": existing, "incoming": incoming}
            )
    if conflicts and not force:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "import_overwrite_confirm",
                "message": "本次文件条数少于同日已有数据，继续导入会覆盖旧数据，请确认后重试",
                "conflicts": conflicts,
            },
        )

    db.query(OldPackageMigrationRecord).filter(
        OldPackageMigrationRecord.record_date.in_(dates)
    ).delete(synchronize_session=False)
    for record in records:
        record["import_batch"] = batch
    db.bulk_insert_mappings(OldPackageMigrationRecord, records)
    db.commit()
    log_operation(
        db,
        current_user["id"],
        "import_old_package_migrations",
        "old_package_migration",
        None,
        {
            "batch": batch,
            "count": len(records),
            "skipped": skipped,
            "dates": [d.isoformat() for d in dates],
            "force": bool(force),
        },
    )
    return {
        "count": len(records),
        "skipped": skipped,
        "batch": batch,
        "dates": [d.isoformat() for d in dates],
        "source": "旧套餐迁转CSV",
    }


def _detail_response(
    db: Session,
    current_user: dict,
    module: str,
    page: int,
    limit: int,
    start: Optional[date],
    end: Optional[date],
    filters: Dict[str, Any],
):
    rows, _emps, resolve_group, leader_map = _filtered_rows(
        db, current_user, module, start, end, filters
    )
    total = len(rows)
    start_idx = (page - 1) * limit
    page_rows = rows[start_idx : start_idx + limit]
    return {
        "items": [
            _serialize_record(record, emp, resolve_group, leader_map)
            for record, emp, _meta in page_rows
        ],
        "total": total,
    }


@router.get("", response_model=dict)
def get_old_package_migrations(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=200),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    year_month: Optional[str] = None,
    batch: Optional[str] = None,
    user_code: Optional[str] = None,
    name: Optional[str] = None,
    team: Optional[str] = None,
    class_name: Optional[str] = None,
    department_group: Optional[str] = None,
    dept: Optional[str] = None,
    direction: Optional[str] = None,
    old_product_id: Optional[str] = None,
    old_product_name: Optional[str] = None,
    new_product_id: Optional[str] = None,
    new_product_name: Optional[str] = None,
    service_no: Optional[str] = None,
    hit_user_info: Optional[str] = None,
    hit_old_product: Optional[str] = None,
    hit_xs: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration.view")
    if year_month:
        start, end = _resolve_range(year_month, None, None)
    else:
        start, end = _date_param(start_date), _date_param(end_date)
    filters = {
        key: value
        for key, value in locals().items()
        if key in DETAIL_FILTER_KEYS
    }
    return _detail_response(
        db, current_user, "old_package_migration", page, limit, start, end, filters
    )


def _detail_export(filters: Dict[str, Any]):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "接触ID",
            "数据日期",
            "月份",
            "日期（日）",
            "呼入呼出标识",
            "客服工号",
            "员工姓名",
            "班组",
            "部门",
            "部门组",
            "组长",
            "业务号码",
            "用户标签表命中标记",
            "旧产品命中标记",
            "直办表命中标记",
            "旧产品ID",
            "旧产品名称",
            "新产品ID",
            "新产品名称",
            "批次",
        ]
    )
    for row in filters["rows"]:
        writer.writerow(
            [
                row["contact_id"],
                row["record_date"],
                row["month_id"],
                row["day_id"],
                row["code_contact_direction"],
                row["user_code"],
                row["name"],
                row["team"],
                row["dept"],
                row["dept_group"],
                row["leader"],
                row["service_no"],
                row["hit_user_info"],
                row["hit_old_product"],
                row["hit_xs"],
                row["old_product_id"],
                row["old_product_name"],
                row["new_product_id"],
                row["new_product_name"],
                row["import_batch"],
            ]
        )
    return output.getvalue()


@router.get("/export")
def export_old_package_migrations(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    year_month: Optional[str] = None,
    batch: Optional[str] = None,
    user_code: Optional[str] = None,
    name: Optional[str] = None,
    team: Optional[str] = None,
    class_name: Optional[str] = None,
    department_group: Optional[str] = None,
    dept: Optional[str] = None,
    direction: Optional[str] = None,
    old_product_id: Optional[str] = None,
    old_product_name: Optional[str] = None,
    new_product_id: Optional[str] = None,
    new_product_name: Optional[str] = None,
    service_no: Optional[str] = None,
    hit_user_info: Optional[str] = None,
    hit_old_product: Optional[str] = None,
    hit_xs: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration.export")
    if year_month:
        start, end = _resolve_range(year_month, None, None)
    else:
        start, end = _date_param(start_date), _date_param(end_date)
    filters = {key: value for key, value in locals().items() if key in DETAIL_FILTER_KEYS}
    rows, _emps, resolve_group, leader_map = _filtered_rows(
        db, current_user, "old_package_migration", start, end, filters
    )
    filters["rows"] = [
        _serialize_record(record, emp, resolve_group, leader_map)
        for record, emp, _meta in rows
    ]
    output = _detail_export(filters)
    start_label = start.isoformat() if start else "全部"
    end_label = end.isoformat() if end else "全部"
    filename = f"旧套餐迁转明细_{start_label}_{end_label}.csv"
    encoded = quote(filename)
    log_operation(
        db,
        current_user["id"],
        "export_old_package_migrations",
        "old_package_migration",
        None,
        {
            "count": len(rows),
            "start_date": start.isoformat() if start else None,
            "end_date": end.isoformat() if end else None,
        },
    )
    return StreamingResponse(
        iter(["\ufeff" + output]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


def _rate(numerator: int, denominator: int) -> Optional[float]:
    return round(numerator / denominator, 4) if denominator else None


def _grouping_mask(total: int, grouped: tuple[int, ...]) -> int:
    grouped_set = set(grouped)
    return sum(
        1 << (total - 1 - index)
        for index in range(total)
        if index not in grouped_set
    )


def _department_group_entries(db: Session) -> List[Tuple[str, str, int]]:
    rows = (
        db.query(DepartmentGroupPath.path, DepartmentGroup.name, DepartmentGroup.id)
        .join(DepartmentGroup, DepartmentGroup.id == DepartmentGroupPath.group_id)
        .filter(DepartmentGroup.is_active.is_(True))
        .all()
    )
    rows.sort(key=lambda item: (-len((item[0] or "").strip()), item[2]))
    return [
        ((path or "").strip(), name, group_id)
        for path, name, group_id in rows
        if (path or "").strip() and name
    ]


def _resolve_department_group(dept: Optional[str], entries: List[Tuple[str, str, int]]) -> str:
    target = (dept or "").strip()
    if not target:
        return ""
    for path, name, _group_id in entries:
        if target.startswith(path):
            return name
    return ""


def _report_sql_expressions(entries: List[Tuple[str, str, int]]):
    dept_expr = "COALESCE(NULLIF(TRIM(e.assign_dept), ''), TRIM(e.dept), '')"
    team_expr = (
        "COALESCE(NULLIF(TRIM(e.assign_team), ''), NULLIF(TRIM(e.team), ''), :unassigned_team)"
    )
    class_expr = f"REGEXP_REPLACE({team_expr}, '[0-9]+组$', '')"
    if entries:
        cases = " ".join(
            f"WHEN {dept_expr} LIKE :group_path_{index} THEN :group_name_{index}"
            for index in range(len(entries))
        )
        group_expr = f"(CASE {cases} ELSE '' END)"
    else:
        group_expr = "''"
    return dept_expr, team_expr, class_expr, group_expr


def _report_conditions(
    filters: Dict[str, Any],
    current_user: dict,
    module: str,
    entries: List[Tuple[str, str, int]],
    start: date,
    end: date,
    include_employee_filters: bool = True,
):
    dept_expr, team_expr, class_expr, group_expr = _report_sql_expressions(entries)
    conditions: List[str] = []
    params: Dict[str, Any] = {
        "start_date": start,
        "end_date": end,
        "unassigned_team": UNASSIGNED_TEAM,
        "unassigned_emp": UNASSIGNED_EMP,
    }
    for index, (path, name, _group_id) in enumerate(entries):
        params[f"group_path_{index}"] = f"{path}%"
        params[f"group_name_{index}"] = name

    if not is_all_scope(current_user, module):
        paths = get_user_scope_paths(current_user)
        if not paths:
            conditions.append("FALSE")
        else:
            scope_clauses = []
            for index, path in enumerate(paths):
                params[f"scope_path_{index}"] = f"{path}%"
                scope_clauses.append(f"e.dept LIKE :scope_path_{index}")
            conditions.append("(" + " OR ".join(scope_clauses) + ")")

    conditions.append("r.record_date >= :start_date")
    conditions.append("r.record_date <= :end_date")

    filters = filters or {}
    if filters.get("user_code"):
        conditions.append("r.user_code ILIKE :user_code")
        params["user_code"] = f"%{filters['user_code']}%"
    if filters.get("direction"):
        conditions.append("r.code_contact_direction = :direction")
        params["direction"] = filters["direction"]
    for field in (
        "old_product_id",
        "old_product_name",
        "new_product_id",
        "new_product_name",
        "service_no",
    ):
        if filters.get(field):
            conditions.append(f"r.{field} ILIKE :{field}")
            params[field] = f"%{filters[field]}%"
    for field in ("hit_user_info", "hit_old_product", "hit_xs"):
        flag = _flag_filter(filters.get(field))
        if flag is not None:
            conditions.append(f"r.{field} = :{field}")
            params[field] = flag

    if include_employee_filters:
        if filters.get("dept"):
            conditions.append(f"{dept_expr} = :dept")
            params["dept"] = str(filters["dept"]).strip()
        if filters.get("department_group"):
            conditions.append(f"{group_expr} = :department_group")
            params["department_group"] = str(filters["department_group"]).strip()
        if filters.get("team"):
            conditions.append(f"{team_expr} = :team")
            params["team"] = str(filters["team"]).strip()
        if filters.get("class_name"):
            conditions.append(f"{class_expr} = :class_name")
            params["class_name"] = str(filters["class_name"]).strip()
        if filters.get("name"):
            conditions.append(
                "(COALESCE(NULLIF(TRIM(e.name), ''), r.create_name, '') || ' ' || "
                "COALESCE(r.create_name, '')) ILIKE :name"
            )
            params["name"] = f"%{str(filters['name']).strip()}%"

    return conditions, params, dept_expr, team_expr, class_expr


def _report_base_sql(conditions: List[str], dept_expr: str, team_expr: str, class_expr: str) -> str:
    return f"""
        SELECT
            r.record_date,
            r.contact_id,
            r.hit_old_product,
            r.hit_xs,
            {dept_expr} AS dept,
            {team_expr} AS team,
            {class_expr} AS class_name,
            COALESCE(NULLIF(r.code_contact_direction, ''), '未识别') AS direction,
            r.code_contact_direction AS raw_direction,
            COALESCE(r.old_product_id, '') AS old_product_id,
            COALESCE(r.old_product_name, '') AS old_product_name,
            COALESCE(r.new_product_id, '') AS new_product_id,
            COALESCE(r.new_product_name, '') AS new_product_name,
            COALESCE(NULLIF(UPPER(TRIM(r.user_code)), ''), :unassigned_emp) AS person_key
        FROM old_package_migration_records r
        LEFT JOIN employees e ON UPPER(TRIM(e.emp_no)) = UPPER(TRIM(r.user_code))
        WHERE {' AND '.join(conditions)}
    """


def _report_metrics_from_row(row) -> Dict[str, Any]:
    contact_count = int(row["contact_count"] or 0)
    hit_old_product_count = int(row["hit_old_product_count"] or 0)
    migration_count = int(row["migration_count"] or 0)
    return {
        "contact_count": contact_count,
        "hit_old_product_count": hit_old_product_count,
        "migration_count": migration_count,
        "call_in_count": int(row["call_in_count"] or 0),
        "call_out_count": int(row["call_out_count"] or 0),
        "hit_old_product_rate": _rate(hit_old_product_count, contact_count),
        "migration_rate": _rate(migration_count, contact_count),
    }


def _collect_options_from_query(
    db: Session,
    conditions: List[str],
    params: Dict[str, Any],
    dept_expr: str,
    team_expr: str,
    class_expr: str,
):
    base_sql = _report_base_sql(conditions, dept_expr, team_expr, class_expr)
    sql = f"""
        WITH base AS ({base_sql})
        SELECT
            GROUPING(team, class_name, raw_direction, old_product_id, old_product_name,
                     new_product_id, new_product_name) AS gmask,
            team, class_name, raw_direction, old_product_id, old_product_name,
            new_product_id, new_product_name
        FROM base
        GROUP BY GROUPING SETS (
            (team),
            (class_name),
            (raw_direction),
            (old_product_id, old_product_name),
            (new_product_id, new_product_name)
        )
    """
    rows = db.execute(text(sql), params).mappings().all()
    total = 7
    masks = {
        "team": _grouping_mask(total, (0,)),
        "class": _grouping_mask(total, (1,)),
        "direction": _grouping_mask(total, (2,)),
        "old_product": _grouping_mask(total, (3, 4)),
        "new_product": _grouping_mask(total, (5, 6)),
    }
    result = {
        "teams": set(),
        "classes": set(),
        "directions": set(),
        "old_products": set(),
        "new_products": set(),
    }
    for row in rows:
        mask = int(row["gmask"])
        if mask == masks["team"]:
            if row["team"] and row["team"] != UNASSIGNED_TEAM:
                result["teams"].add(row["team"])
        elif mask == masks["class"]:
            if row["class_name"] and row["class_name"] != UNASSIGNED_TEAM:
                result["classes"].add(row["class_name"])
        elif mask == masks["direction"]:
            if row["raw_direction"]:
                result["directions"].add(row["raw_direction"])
        elif mask == masks["old_product"]:
            if row["old_product_name"]:
                result["old_products"].add(row["old_product_name"])
        elif mask == masks["new_product"]:
            if row["new_product_name"]:
                result["new_products"].add(row["new_product_name"])
    return result


def _compute_report(
    db: Session,
    start: date,
    end: date,
    filters: Dict[str, Any],
    current_user: dict,
) -> Dict[str, Any]:
    entries = _department_group_entries(db)
    conditions, params, dept_expr, team_expr, class_expr = _report_conditions(
        filters,
        current_user,
        "old_package_migration_report",
        entries,
        start,
        end,
        include_employee_filters=True,
    )
    base_sql = _report_base_sql(conditions, dept_expr, team_expr, class_expr)
    report_sql = f"""
        WITH base AS ({base_sql})
        SELECT
            GROUPING(dept, team, class_name, record_date, direction,
                     old_product_id, old_product_name, new_product_id, new_product_name) AS gmask,
            dept, team, class_name, record_date, direction,
            old_product_id, old_product_name, new_product_id, new_product_name,
            COUNT(DISTINCT contact_id) AS contact_count,
            COUNT(DISTINCT CASE WHEN hit_old_product THEN contact_id END) AS hit_old_product_count,
            COUNT(DISTINCT CASE WHEN hit_old_product AND hit_xs THEN contact_id END) AS migration_count,
            COUNT(DISTINCT CASE WHEN direction LIKE '呼入%' THEN contact_id END) AS call_in_count,
            COUNT(DISTINCT CASE WHEN direction LIKE '呼出%' THEN contact_id END) AS call_out_count,
            COUNT(DISTINCT person_key) AS people
        FROM base
        GROUP BY GROUPING SETS (
            (),
            (dept, team),
            (dept, class_name),
            (record_date),
            (direction),
            (old_product_id, old_product_name),
            (new_product_id, new_product_name)
        )
    """
    rows = db.execute(text(report_sql), params).mappings().all()

    total_groups = 9
    stats_mask = _grouping_mask(total_groups, ())
    team_mask = _grouping_mask(total_groups, (0, 1))
    class_mask = _grouping_mask(total_groups, (0, 2))
    day_mask = _grouping_mask(total_groups, (3,))
    direction_mask = _grouping_mask(total_groups, (4,))
    old_product_mask = _grouping_mask(total_groups, (5, 6))
    new_product_mask = _grouping_mask(total_groups, (7, 8))

    leaders = (
        db.query(Employee)
        .filter(Employee.role == "组长", Employee.status == "在职")
        .all()
    )
    leader_map = build_team_leader_map(leaders)

    stats: Dict[str, Any] = {}
    team_items: List[Dict[str, Any]] = []
    class_items: List[Dict[str, Any]] = []
    day_items: List[Dict[str, Any]] = []
    direction_items: List[Dict[str, Any]] = []
    old_product_items: List[Dict[str, Any]] = []
    new_product_items: List[Dict[str, Any]] = []

    derived_options = {
        "teams": set(),
        "classes": set(),
        "directions": set(),
        "old_products": set(),
        "new_products": set(),
    }

    for row in rows:
        mask = int(row["gmask"])
        metrics = _report_metrics_from_row(row)
        people = int(row["people"] or 0)
        if mask == stats_mask:
            stats = {
                **metrics,
                "people_count": people,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
            }
        elif mask == team_mask:
            team = row["team"] or UNASSIGNED_TEAM
            dept = row["dept"] or ""
            team_items.append(
                {
                    **metrics,
                    "people": people,
                    "dept": dept,
                    "dept_group": _resolve_department_group(dept, entries),
                    "team": team,
                    "leader": leader_map.get((dept, team), ""),
                }
            )
            if team != UNASSIGNED_TEAM:
                derived_options["teams"].add(team)
        elif mask == class_mask:
            class_name = row["class_name"] or UNASSIGNED_TEAM
            dept = row["dept"] or ""
            class_items.append(
                {
                    **metrics,
                    "people": people,
                    "dept": dept,
                    "dept_group": _resolve_department_group(dept, entries),
                    "class_name": class_name,
                }
            )
            if class_name != UNASSIGNED_TEAM:
                derived_options["classes"].add(class_name)
        elif mask == day_mask:
            day_items.append(
                {
                    **metrics,
                    "people": people,
                    "date": row["record_date"].isoformat() if row["record_date"] else "",
                }
            )
        elif mask == direction_mask:
            direction = row["direction"] or "未识别"
            direction_items.append({**metrics, "people": people, "direction": direction})
            if direction != "未识别":
                derived_options["directions"].add(direction)
        elif mask == old_product_mask:
            old_id = row["old_product_id"] or ""
            old_name = row["old_product_name"] or ""
            old_product_items.append(
                {
                    **metrics,
                    "people": people,
                    "old_product_id": old_id,
                    "old_product_name": old_name,
                }
            )
            if old_name:
                derived_options["old_products"].add(old_name)
        elif mask == new_product_mask:
            new_id = row["new_product_id"] or ""
            new_name = row["new_product_name"] or ""
            new_product_items.append(
                {
                    **metrics,
                    "people": people,
                    "new_product_id": new_id,
                    "new_product_name": new_name,
                }
            )
            if new_name:
                derived_options["new_products"].add(new_name)

    def sort_metric_items(items: List[Dict[str, Any]], label_key: str):
        items.sort(
            key=lambda item: (
                item["contact_count"],
                item["migration_count"],
                item.get(label_key) or "",
            ),
            reverse=True,
        )

    sort_metric_items(team_items, "team")
    sort_metric_items(class_items, "class_name")
    day_items.sort(key=lambda item: item.get("date") or "")
    direction_order = {name: index for index, name in enumerate(DIRECTIONS + ["未识别"])}
    direction_items.sort(key=lambda item: direction_order.get(item.get("direction"), 99))
    sort_metric_items(old_product_items, "old_product_name")
    sort_metric_items(new_product_items, "new_product_name")

    has_employee_filters = any(
        filters.get(key) for key in ("dept", "department_group", "team", "class_name", "name")
    )
    if has_employee_filters:
        option_conditions, option_params, opt_dept, opt_team, opt_class = _report_conditions(
            filters,
            current_user,
            "old_package_migration_report",
            entries,
            start,
            end,
            include_employee_filters=False,
        )
        derived_options = _collect_options_from_query(
            db, option_conditions, option_params, opt_dept, opt_team, opt_class
        )

    options = {
        "teams": sorted(derived_options["teams"]),
        "classes": sorted(derived_options["classes"]),
        "department_groups": sorted({name for _path, name, _group_id in entries}),
        "directions": sorted(derived_options["directions"]),
        "old_products": sorted(derived_options["old_products"]),
        "new_products": sorted(derived_options["new_products"]),
    }
    if not stats:
        stats = {
            "contact_count": 0,
            "hit_old_product_count": 0,
            "migration_count": 0,
            "call_in_count": 0,
            "call_out_count": 0,
            "hit_old_product_rate": None,
            "migration_rate": None,
            "people_count": 0,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
    return {
        "stats": stats,
        "teams": team_items,
        "classes": class_items,
        "days": day_items,
        "directions": direction_items,
        "old_products": old_product_items,
        "new_products": new_product_items,
        "options": options,
    }


REPORT_FILTER_KEYS = (
    "dept",
    "department_group",
    "team",
    "class_name",
    "name",
    "emp_no",
    "user_code",
    "direction",
    "old_product_id",
    "old_product_name",
    "new_product_id",
    "new_product_name",
    "service_no",
    "hit_user_info",
    "hit_old_product",
    "hit_xs",
)


@router.get("/report", response_model=dict)
def get_old_package_migration_report(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    year_month: Optional[str] = None,
    dept: Optional[str] = None,
    department_group: Optional[str] = None,
    team: Optional[str] = None,
    class_name: Optional[str] = None,
    name: Optional[str] = None,
    emp_no: Optional[str] = None,
    user_code: Optional[str] = None,
    direction: Optional[str] = None,
    old_product_id: Optional[str] = None,
    old_product_name: Optional[str] = None,
    new_product_id: Optional[str] = None,
    new_product_name: Optional[str] = None,
    service_no: Optional[str] = None,
    hit_user_info: Optional[str] = None,
    hit_old_product: Optional[str] = None,
    hit_xs: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration_report.view")
    start, end = _resolve_range(year_month, start_date, end_date)
    filters = {
        key: value for key, value in locals().items() if key in REPORT_FILTER_KEYS
    }
    if filters.get("emp_no") and not filters.get("user_code"):
        filters["user_code"] = filters["emp_no"]
    return _compute_report(db, start, end, filters, current_user)


@router.get("/report/details", response_model=dict)
def get_old_package_migration_report_details(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=200),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    year_month: Optional[str] = None,
    dept: Optional[str] = None,
    department_group: Optional[str] = None,
    team: Optional[str] = None,
    class_name: Optional[str] = None,
    name: Optional[str] = None,
    emp_no: Optional[str] = None,
    user_code: Optional[str] = None,
    direction: Optional[str] = None,
    old_product_id: Optional[str] = None,
    old_product_name: Optional[str] = None,
    new_product_id: Optional[str] = None,
    new_product_name: Optional[str] = None,
    service_no: Optional[str] = None,
    hit_user_info: Optional[str] = None,
    hit_old_product: Optional[str] = None,
    hit_xs: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration_report.view")
    start, end = _resolve_range(year_month, start_date, end_date)
    filters = {
        key: value for key, value in locals().items() if key in REPORT_FILTER_KEYS
    }
    if filters.get("emp_no") and not filters.get("user_code"):
        filters["user_code"] = filters["emp_no"]
    return _detail_response(
        db,
        current_user,
        "old_package_migration_report",
        page,
        limit,
        start,
        end,
        filters,
    )


def _rate_text(value: Optional[float]) -> str:
    if value is None:
        return ""
    return f"{float(value) * 100:.2f}%"


def _metric_row(item: Dict[str, Any]) -> List[Any]:
    return [
        item["contact_count"],
        item["hit_old_product_count"],
        _rate_text(item["hit_old_product_rate"]),
        item["migration_count"],
        _rate_text(item["migration_rate"]),
        item["call_in_count"],
        item["call_out_count"],
    ]


@router.get("/report/details/export")
def export_old_package_migration_report_details(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    year_month: Optional[str] = None,
    dept: Optional[str] = None,
    department_group: Optional[str] = None,
    team: Optional[str] = None,
    class_name: Optional[str] = None,
    name: Optional[str] = None,
    emp_no: Optional[str] = None,
    user_code: Optional[str] = None,
    direction: Optional[str] = None,
    old_product_id: Optional[str] = None,
    old_product_name: Optional[str] = None,
    new_product_id: Optional[str] = None,
    new_product_name: Optional[str] = None,
    service_no: Optional[str] = None,
    hit_user_info: Optional[str] = None,
    hit_old_product: Optional[str] = None,
    hit_xs: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration_report.export")
    start, end = _resolve_range(year_month, start_date, end_date)
    filters = {key: value for key, value in locals().items() if key in REPORT_FILTER_KEYS}
    if filters.get("emp_no") and not filters.get("user_code"):
        filters["user_code"] = filters["emp_no"]
    rows, _emps, resolve_group, leader_map = _filtered_rows(
        db, current_user, "old_package_migration_report", start, end, filters
    )
    filters["rows"] = [
        _serialize_record(record, emp, resolve_group, leader_map)
        for record, emp, _meta in rows
    ]
    output = _detail_export(filters)
    filename = f"旧套餐迁转明细_{start.isoformat()}_{end.isoformat()}.csv"
    encoded = quote(filename)
    log_operation(
        db,
        current_user["id"],
        "export_old_package_migration_report_details",
        "old_package_migration_report",
        None,
        {"count": len(rows), "start_date": start.isoformat(), "end_date": end.isoformat()},
    )
    return StreamingResponse(
        iter(["\ufeff" + output]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


REPORT_DIMENSIONS = (
    "team",
    "class",
    "day",
    "direction",
    "old_product",
    "new_product",
)

METRIC_HEADERS = [
    "接触量",
    "旧产品命中量",
    "旧产品命中率",
    "迁转量",
    "迁转率",
    "呼入量",
    "呼出量",
]


@router.get("/report/export")
def export_old_package_migration_report(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    year_month: Optional[str] = None,
    dimension: str = Query("team"),
    dept: Optional[str] = None,
    department_group: Optional[str] = None,
    team: Optional[str] = None,
    class_name: Optional[str] = None,
    name: Optional[str] = None,
    emp_no: Optional[str] = None,
    user_code: Optional[str] = None,
    direction: Optional[str] = None,
    old_product_id: Optional[str] = None,
    old_product_name: Optional[str] = None,
    new_product_id: Optional[str] = None,
    new_product_name: Optional[str] = None,
    service_no: Optional[str] = None,
    hit_user_info: Optional[str] = None,
    hit_old_product: Optional[str] = None,
    hit_xs: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration_report.export")
    if dimension not in REPORT_DIMENSIONS:
        raise HTTPException(status_code=400, detail="不支持的导出维度")
    start, end = _resolve_range(year_month, start_date, end_date)
    filters = {key: value for key, value in locals().items() if key in REPORT_FILTER_KEYS}
    if filters.get("emp_no") and not filters.get("user_code"):
        filters["user_code"] = filters["emp_no"]
    data = _compute_report(db, start, end, filters, current_user)

    output = io.StringIO()
    writer = csv.writer(output)
    if dimension == "team":
        writer.writerow(["部门组", "部门", "班组", "组长", "人数"] + METRIC_HEADERS)
        for item in data["teams"]:
            writer.writerow(
                [
                    item["dept_group"],
                    item["dept"],
                    item["team"],
                    item["leader"],
                    item["people"],
                ]
                + _metric_row(item)
            )
    elif dimension == "class":
        writer.writerow(["部门组", "部门", "班级", "人数"] + METRIC_HEADERS)
        for item in data["classes"]:
            writer.writerow(
                [item["dept_group"], item["dept"], item["class_name"], item["people"]]
                + _metric_row(item)
            )
    elif dimension == "day":
        writer.writerow(["日期", "人数"] + METRIC_HEADERS)
        for item in data["days"]:
            writer.writerow([item["date"], item["people"]] + _metric_row(item))
    elif dimension == "direction":
        writer.writerow(["呼入呼出标识", "人数"] + METRIC_HEADERS)
        for item in data["directions"]:
            writer.writerow([item["direction"], item["people"]] + _metric_row(item))
    elif dimension == "old_product":
        writer.writerow(["旧产品ID", "旧产品名称", "人数"] + METRIC_HEADERS)
        for item in data["old_products"]:
            writer.writerow(
                [item["old_product_id"], item["old_product_name"], item["people"]]
                + _metric_row(item)
            )
    elif dimension == "new_product":
        writer.writerow(["新产品ID", "新产品名称", "人数"] + METRIC_HEADERS)
        for item in data["new_products"]:
            writer.writerow(
                [item["new_product_id"], item["new_product_name"], item["people"]]
                + _metric_row(item)
            )
    filename = f"旧套餐迁转报表_{start.isoformat()}_{end.isoformat()}_{dimension}.csv"
    encoded = quote(filename)
    log_operation(
        db,
        current_user["id"],
        "export_old_package_migration_report",
        "old_package_migration_report",
        None,
        {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "dimension": dimension,
        },
    )
    return StreamingResponse(
        iter(["\ufeff" + output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


@router.delete("/by-date", response_model=dict)
def delete_old_package_migrations_by_date(
    date: str = Query(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration.delete")
    require_all_scope(
        current_user, "仅全部数据权限的账号可删除旧套餐迁转数据", "old_package_migration"
    )
    target = _date_param(date)
    count = (
        db.query(OldPackageMigrationRecord)
        .filter(OldPackageMigrationRecord.record_date == target)
        .delete(synchronize_session=False)
    )
    db.commit()
    log_operation(
        db,
        current_user["id"],
        "delete_old_package_migrations_by_date",
        "old_package_migration",
        None,
        {"date": date, "count": count},
    )
    return {"count": count}


@router.delete("/import/{batch}", response_model=dict)
def delete_old_package_migrations_batch(
    batch: str,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration.delete")
    require_all_scope(
        current_user, "仅全部数据权限的账号可删除旧套餐迁转数据", "old_package_migration"
    )
    count = (
        db.query(OldPackageMigrationRecord)
        .filter(OldPackageMigrationRecord.import_batch == batch)
        .delete(synchronize_session=False)
    )
    db.commit()
    log_operation(
        db,
        current_user["id"],
        "delete_old_package_migrations_batch",
        "old_package_migration",
        None,
        {"batch": batch, "count": count},
    )
    return {"count": count}


@router.delete("/{record_id}", response_model=dict)
def delete_old_package_migration(
    record_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "old_package_migration.delete")
    require_all_scope(
        current_user, "仅全部数据权限的账号可删除旧套餐迁转数据", "old_package_migration"
    )
    record = (
        db.query(OldPackageMigrationRecord)
        .filter(OldPackageMigrationRecord.id == record_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="记录不存在")
    db.delete(record)
    db.commit()
    log_operation(
        db,
        current_user["id"],
        "delete_old_package_migration",
        "old_package_migration",
        record_id,
        {"contact_id": record.contact_id, "record_date": record.record_date.isoformat()},
    )
    return {"message": "删除成功"}
