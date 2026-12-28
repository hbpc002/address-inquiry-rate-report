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
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.data_scope import (
    apply_old_package_migration_scope,
    build_department_group_context,
    require_all_scope,
)
from app.core.security import get_current_user, require_permission
from app.core.team_identity import (
    build_team_leader_map,
    effective_dept,
    effective_team,
)
from app.models.database import get_db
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


def _new_bucket() -> Dict[str, set]:
    return {
        "contacts": set(),
        "user_info": set(),
        "old_product": set(),
        "xs": set(),
        "migration": set(),
        "inbound": set(),
        "outbound": set(),
        "people": set(),
    }


def _bucket_add(bucket: Dict[str, set], record: OldPackageMigrationRecord):
    contact_id = record.contact_id or f"id:{record.id}"
    bucket["contacts"].add(contact_id)
    bucket["people"].add(_norm_emp_no(record.user_code) or UNASSIGNED_EMP)
    if record.hit_user_info:
        bucket["user_info"].add(contact_id)
    if record.hit_old_product:
        bucket["old_product"].add(contact_id)
    if record.hit_xs:
        bucket["xs"].add(contact_id)
    if record.hit_old_product and record.hit_xs:
        bucket["migration"].add(contact_id)
    direction = record.code_contact_direction or ""
    if direction.startswith("呼入"):
        bucket["inbound"].add(contact_id)
    elif direction.startswith("呼出"):
        bucket["outbound"].add(contact_id)


def _rate(numerator: int, denominator: int) -> Optional[float]:
    return round(numerator / denominator, 4) if denominator else None


def _finalize_bucket(bucket: Dict[str, set]) -> Dict[str, Any]:
    contact_count = len(bucket["contacts"])
    hit_user_info_count = len(bucket["user_info"])
    hit_old_product_count = len(bucket["old_product"])
    hit_xs_count = len(bucket["xs"])
    migration_count = len(bucket["migration"])
    return {
        "contact_count": contact_count,
        "hit_user_info_count": hit_user_info_count,
        "hit_old_product_count": hit_old_product_count,
        "hit_xs_count": hit_xs_count,
        "migration_count": migration_count,
        "call_in_count": len(bucket["inbound"]),
        "call_out_count": len(bucket["outbound"]),
        "hit_user_info_rate": _rate(hit_user_info_count, contact_count),
        "hit_old_product_rate": _rate(hit_old_product_count, contact_count),
        "hit_xs_rate": _rate(hit_xs_count, contact_count),
        "migration_rate": _rate(migration_count, contact_count),
    }


def _compute_report(
    db: Session,
    start: date,
    end: date,
    filters: Dict[str, Any],
    current_user: dict,
) -> Dict[str, Any]:
    all_records = _load_records(
        db,
        current_user,
        "old_package_migration_report",
        start,
        end,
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
        ordered=False,
    )
    emps = _emp_map(db)
    department_groups, resolve_group = build_department_group_context(db)
    leader_map = build_team_leader_map(emps.values())

    option_teams = set()
    option_classes = set()
    option_directions = set()
    option_old_products = set()
    option_new_products = set()

    employees: Dict[str, Dict[str, Any]] = {}
    teams: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    classes: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    days: Dict[str, Dict[str, Any]] = {}
    directions: Dict[str, Dict[str, Any]] = {}
    old_products: Dict[Tuple[str, str], Dict[str, Any]] = {}
    new_products: Dict[Tuple[str, str], Dict[str, Any]] = {}
    total_bucket = _new_bucket()

    for record in all_records:
        emp = emps.get(_norm_emp_no(record.user_code))
        meta = _record_meta(record, emp)
        if meta["team"] and meta["team"] != UNASSIGNED_TEAM:
            option_teams.add(meta["team"])
        if meta["class_name"] and meta["class_name"] != UNASSIGNED_TEAM:
            option_classes.add(meta["class_name"])
        if record.code_contact_direction:
            option_directions.add(record.code_contact_direction)
        if record.old_product_name:
            option_old_products.add(record.old_product_name)
        if record.new_product_name:
            option_new_products.add(record.new_product_name)
        if not _matches_employee_filters(record, emp, meta, filters, resolve_group):
            continue

        user_code_key = _norm_emp_no(record.user_code) or UNASSIGNED_EMP
        dept_group = resolve_group(meta["dept"])
        emp_bucket = employees.setdefault(
            user_code_key,
            {
                **_new_bucket(),
                "user_code": record.user_code or "",
                "name": meta["name"],
                "team": meta["team"],
                "dept": meta["dept"],
                "dept_group": dept_group,
                "class_name": meta["class_name"],
            },
        )
        _bucket_add(emp_bucket, record)

        team_bucket = teams.setdefault(
            (meta["dept"], dept_group, meta["team"]),
            {
                **_new_bucket(),
                "dept": meta["dept"],
                "dept_group": dept_group,
                "team": meta["team"],
                "leader": leader_map.get((meta["dept"], meta["team"]), ""),
            },
        )
        _bucket_add(team_bucket, record)

        class_bucket = classes.setdefault(
            (meta["dept"], dept_group, meta["class_name"]),
            {
                **_new_bucket(),
                "dept": meta["dept"],
                "dept_group": dept_group,
                "class_name": meta["class_name"],
            },
        )
        _bucket_add(class_bucket, record)

        day_key = record.record_date.isoformat() if record.record_date else ""
        day_bucket = days.setdefault(day_key, {**_new_bucket(), "date": day_key})
        _bucket_add(day_bucket, record)

        direction_key = record.code_contact_direction or "未识别"
        direction_bucket = directions.setdefault(
            direction_key, {**_new_bucket(), "direction": direction_key}
        )
        _bucket_add(direction_bucket, record)

        old_key = (record.old_product_id or "", record.old_product_name or "")
        old_bucket = old_products.setdefault(
            old_key,
            {
                **_new_bucket(),
                "old_product_id": old_key[0],
                "old_product_name": old_key[1],
            },
        )
        _bucket_add(old_bucket, record)

        new_key = (record.new_product_id or "", record.new_product_name or "")
        new_bucket = new_products.setdefault(
            new_key,
            {
                **_new_bucket(),
                "new_product_id": new_key[0],
                "new_product_name": new_key[1],
            },
        )
        _bucket_add(new_bucket, record)

        _bucket_add(total_bucket, record)

    options = {
        "teams": sorted(option_teams),
        "classes": sorted(option_classes),
        "department_groups": department_groups,
        "directions": sorted(option_directions),
        "old_products": sorted(option_old_products),
        "new_products": sorted(option_new_products),
    }

    def finalize_items(mapping, extra_fields=()):
        items = []
        for bucket in mapping.values():
            item = _finalize_bucket(bucket)
            item["people"] = len(bucket["people"])
            for field in extra_fields:
                item[field] = bucket.get(field, "")
            items.append(item)
        items.sort(
            key=lambda item: (
                item["contact_count"],
                item["migration_count"],
                item.get("team") or item.get("name") or item.get("direction") or "",
            ),
            reverse=True,
        )
        return items

    employee_items = finalize_items(
        employees, ("user_code", "name", "team", "dept", "dept_group", "class_name")
    )
    team_items = finalize_items(teams, ("dept", "dept_group", "team", "leader"))
    class_items = finalize_items(classes, ("dept", "dept_group", "class_name"))
    day_items = finalize_items(days, ("date",))
    day_items.sort(key=lambda item: item.get("date") or "")
    direction_items = finalize_items(directions, ("direction",))
    order = {name: index for index, name in enumerate(DIRECTIONS + ["未识别"])}
    direction_items.sort(key=lambda item: order.get(item.get("direction"), 99))
    old_product_items = finalize_items(
        old_products, ("old_product_id", "old_product_name")
    )
    new_product_items = finalize_items(
        new_products, ("new_product_id", "new_product_name")
    )

    stats = _finalize_bucket(total_bucket)
    stats.update(
        {
            "people_count": len(total_bucket["people"]),
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
    )
    return {
        "stats": stats,
        "employees": employee_items,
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
        item["hit_user_info_count"],
        _rate_text(item["hit_user_info_rate"]),
        item["hit_old_product_count"],
        _rate_text(item["hit_old_product_rate"]),
        item["hit_xs_count"],
        _rate_text(item["hit_xs_rate"]),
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


METRIC_HEADERS = [
    "接触量",
    "用户标签表命中量",
    "用户标签表命中率",
    "旧产品命中量",
    "旧产品命中率",
    "直办命中量",
    "直办命中率",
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
    dimension: str = Query("employee"),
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
    else:
        writer.writerow(["客服工号", "姓名", "班组", "部门", "部门组", "班级"] + METRIC_HEADERS)
        for item in data["employees"]:
            writer.writerow(
                [
                    item["user_code"],
                    item["name"],
                    item["team"],
                    item["dept"],
                    item["dept_group"],
                    item["class_name"],
                ]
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
