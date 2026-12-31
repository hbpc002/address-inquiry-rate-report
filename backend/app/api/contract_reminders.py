from __future__ import annotations

import io
from datetime import date, datetime, timedelta
from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_permission
from app.models.contract_reminder import (
    ContractReminderDelivery,
    ContractReminderRun,
    ContractReminderSetting,
    ContractRosterEntry,
    ContractRosterImport,
)
from app.models.database import get_db
from app.models.operation_log import OperationLog
from app.models.user import User
from app.services.contract_reminders import (
    DEFAULT_ADVANCE_DAYS,
    DEFAULT_CONTENT,
    DEFAULT_TITLE,
    ALLOWED_VARIABLES,
    build_dedupe_key,
    cancel_reminder_mark,
    format_local_datetime,
    get_local_now,
    get_settings_row,
    get_today,
    latest_deliveries_by_keys,
    normalize_advance_days,
    run_due_reminders,
    select_trigger,
    serialize_settings,
    send_test_message,
    set_webhook,
    validate_content_template,
    validate_send_time,
)
from app.services.contract_rosters import (
    FIELD_CATALOG,
    FIELD_BY_KEY,
    TemplateFormatError,
    derive_entry_fields,
    export_roster_workbook,
    normalize_roster_data,
    parse_contract_end,
    parse_iso_date,
    parse_roster_workbook,
)
from app.utils.logger import log_operation

router = APIRouter(prefix="/api/contract-reminders", tags=["合约到期提醒"])

STATUS_LABELS = {
    "open_ended": "长期合约",
    "fixed": "固定期限",
    "invalid": "日期异常",
    "blank": "未填写",
}


class EntryPayload(BaseModel):
    data: dict[str, Any]


class SettingsPayload(BaseModel):
    enabled: bool = False
    advance_days: list[int] = DEFAULT_ADVANCE_DAYS
    send_time: str = "09:00"
    message_type: str = "text"
    title: str = DEFAULT_TITLE
    content_template: str = DEFAULT_CONTENT
    webhook_url: Optional[str] = None
    clear_webhook: bool = False


def _today(db: Session) -> date:
    setting = get_settings_row(db)
    return get_today(tz_name=setting.timezone or "Asia/Shanghai")


def _entry_selected_trigger(entry: ContractRosterEntry, thresholds: list[int], today: date):
    selected = select_trigger(entry.contract_end_date, thresholds, today)
    if not selected or not entry.contract_end_date:
        return None, None
    key = build_dedupe_key(entry.subject_key, entry.contract_end_date, selected["dedupe_suffix"])
    return key, selected


def _entry_reminder_mark(entry: ContractRosterEntry, selected, delivery, tz_name: str) -> Optional[dict[str, Any]]:
    if not selected or not entry.contract_end_date:
        return None
    mark = {
        "applicable": True,
        "trigger_type": selected["trigger_type"],
        "threshold_days": selected["threshold_days"],
        "contract_end_date": entry.contract_end_date.isoformat(),
        "status": "not_sent",
        "sent": False,
        "delivery_id": None,
        "delivery_status": None,
        "sent_at": None,
        "cancelled_at": None,
    }
    if not delivery:
        return mark
    mark["delivery_id"] = delivery.id
    mark["delivery_status"] = delivery.status
    mark["sent_at"] = format_local_datetime(delivery.sent_at, tz_name)
    mark["cancelled_at"] = format_local_datetime(delivery.cancelled_at, tz_name)
    if delivery.status == "sent" and delivery.cancelled_at is None:
        mark["status"] = "sent"
        mark["sent"] = True
    elif delivery.status == "sent" and delivery.cancelled_at is not None:
        mark["status"] = "cancelled"
    elif delivery.status in {"pending", "failed"}:
        mark["status"] = delivery.status
    return mark


def _entry_response(
    entry: ContractRosterEntry,
    today: date,
    thresholds: list[int],
    tz_name: str = "Asia/Shanghai",
    selected=None,
    delivery=None,
) -> dict[str, Any]:
    days = None
    status = entry.contract_kind or "blank"
    eligible = False
    if entry.contract_end_date:
        days = (entry.contract_end_date - today).days
        if days < 0:
            status = "expired"
        else:
            max_days = max(thresholds or DEFAULT_ADVANCE_DAYS)
            status = "due" if days <= max_days else "normal"
            eligible = days <= max_days
    elif entry.contract_kind == "open_ended":
        status = "long_term"
    elif entry.contract_kind == "invalid":
        status = "invalid"
    else:
        status = "blank"
    return {
        "id": entry.id,
        "source_row": entry.source_row,
        "seq": entry.seq,
        "name": entry.name,
        "id_card": entry.id_card,
        "phone": entry.phone,
        "city": entry.city,
        "district": entry.district,
        "department": entry.department,
        "position_level": entry.position_level,
        "contract_end_raw": entry.contract_end_raw,
        "contract_end_date": entry.contract_end_date.isoformat() if entry.contract_end_date else None,
        "contract_kind": entry.contract_kind,
        "contract_kind_label": STATUS_LABELS.get(entry.contract_kind, entry.contract_kind),
        "days_remaining": days,
        "expiry_status": status,
        "reminder_eligible": eligible or status == "expired",
        "reminder_mark": _entry_reminder_mark(entry, selected, delivery, tz_name),
        "data": entry.data or {},
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
        "updated_at": entry.updated_at.isoformat() if entry.updated_at else None,
    }


def _apply_filters(query, *, search=None, city=None, department=None, position=None, status=None, today: date):
    if search:
        keyword = f"%{search.strip()}%"
        query = query.filter(or_(
            ContractRosterEntry.name.ilike(keyword),
            ContractRosterEntry.id_card.ilike(keyword),
            ContractRosterEntry.phone.ilike(keyword),
            ContractRosterEntry.department.ilike(keyword),
            ContractRosterEntry.position_level.ilike(keyword),
        ))
    if city:
        query = query.filter(ContractRosterEntry.city == city)
    if department:
        query = query.filter(ContractRosterEntry.department == department)
    if position:
        query = query.filter(ContractRosterEntry.position_level == position)
    if status and status != "all":
        if status == "long_term":
            query = query.filter(ContractRosterEntry.contract_kind == "open_ended")
        elif status == "invalid":
            query = query.filter(ContractRosterEntry.contract_kind == "invalid")
        elif status == "blank":
            query = query.filter(ContractRosterEntry.contract_kind == "blank")
        elif status == "fixed":
            query = query.filter(ContractRosterEntry.contract_kind == "fixed")
        elif status == "expired":
            query = query.filter(
                ContractRosterEntry.contract_kind == "fixed",
                ContractRosterEntry.contract_end_date < today,
            )
        elif status and status.startswith("due") and status[3:].isdigit():
            days = int(status[3:])
            query = query.filter(
                ContractRosterEntry.contract_kind == "fixed",
                ContractRosterEntry.contract_end_date >= today,
                ContractRosterEntry.contract_end_date <= today + timedelta(days=days),
            )
    return query


def _apply_sort(query, sort_by: Optional[str], sort_order: Optional[str]):
    order = (sort_order or "asc").lower()
    if sort_by == "contract_end_time":
        column = ContractRosterEntry.contract_end_date
        if order == "desc":
            return query.order_by(column.desc().nullslast(), ContractRosterEntry.id.asc())
        return query.order_by(column.asc().nullslast(), ContractRosterEntry.id.asc())
    return query.order_by(ContractRosterEntry.seq.asc().nullslast(), ContractRosterEntry.id.asc())


def _prepare_entry_data(raw: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    unknown = [key for key in raw.keys() if key not in FIELD_BY_KEY]
    if unknown:
        raise HTTPException(status_code=400, detail=f"未知字段：{', '.join(unknown[:5])}")
    merged = dict(existing or {})
    merged.update(raw)
    data = normalize_roster_data(merged)
    if not str(data.get("name") or "").strip():
        raise HTTPException(status_code=400, detail="姓名不能为空")
    kind, _end_date, raw_end = parse_contract_end(data.get("contract_end_time"))
    if kind == "invalid":
        raise HTTPException(status_code=400, detail=f"合同终止时间“{raw_end}”无法识别，请填写 YYYY-MM-DD 或“无固定期限”")
    for key, field in FIELD_BY_KEY.items():
        if field["type"] == "date" and data.get(key) not in ("", None) and not parse_iso_date(data.get(key)):
            raise HTTPException(status_code=400, detail=f"{field['label']}格式应为 YYYY-MM-DD")
    return data


@router.get("/meta")
def get_meta(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.view")
    setting = get_settings_row(db)
    return {
        "fields": FIELD_CATALOG,
        "groups": list(dict.fromkeys(item["group"] for item in FIELD_CATALOG)),
        "thresholds": setting.advance_days or DEFAULT_ADVANCE_DAYS,
        "allowed_variables": ALLOWED_VARIABLES,
        "default_title": DEFAULT_TITLE,
        "default_content": DEFAULT_CONTENT,
        "status_labels": STATUS_LABELS,
    }


@router.get("/entries")
def list_entries(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=200),
    search: Optional[str] = None,
    city: Optional[str] = None,
    department: Optional[str] = None,
    position: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_order: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.view")
    setting = get_settings_row(db)
    today = _today(db)
    tz_name = setting.timezone or "Asia/Shanghai"
    thresholds = list(setting.advance_days or DEFAULT_ADVANCE_DAYS)
    query = _apply_filters(
        db.query(ContractRosterEntry), search=search, city=city, department=department,
        position=position, status=status, today=today,
    )
    total = query.count()
    rows = _apply_sort(query, sort_by, sort_order).offset((page - 1) * limit).limit(limit).all()
    contexts = {}
    keys = []
    for row in rows:
        key, selected = _entry_selected_trigger(row, thresholds, today)
        contexts[row.id] = (key, selected)
        if key:
            keys.append(key)
    deliveries = latest_deliveries_by_keys(db, keys)
    items = []
    for row in rows:
        key, selected = contexts.get(row.id, (None, None))
        items.append(_entry_response(
            row, today, thresholds, tz_name=tz_name,
            selected=selected, delivery=deliveries.get(key) if key else None,
        ))
    return {
        "items": items,
        "total": total,
        "page": page,
        "limit": limit,
        "thresholds": thresholds,
        "today": today.isoformat(),
    }


@router.get("/options")
def get_options(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.view")
    def distinct(column):
        rows = db.query(column).filter(column.isnot(None), column != "").distinct().order_by(column).all()
        return [row[0] for row in rows]
    return {
        "cities": distinct(ContractRosterEntry.city),
        "departments": distinct(ContractRosterEntry.department),
        "positions": distinct(ContractRosterEntry.position_level),
    }


@router.post("/entries")
def create_entry(
    payload: EntryPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.maintain")
    data = _prepare_entry_data(payload.data)
    if data.get("seq") in (None, ""):
        max_seq = db.query(func.max(ContractRosterEntry.seq)).scalar() or 0
        data["seq"] = int(max_seq) + 1
    derived = derive_entry_fields(data)
    entry = ContractRosterEntry(**derived, created_by=current_user["id"])
    db.add(entry)
    db.commit()
    db.refresh(entry)
    log_operation(db, current_user["id"], "create_contract_roster", "contract_reminder", entry.id, {
        "name": entry.name,
        "contract_end_time": entry.contract_end_raw,
    })
    return {"id": entry.id}


@router.put("/entries/{entry_id}")
def update_entry(
    entry_id: int,
    payload: EntryPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.maintain")
    entry = db.query(ContractRosterEntry).filter(ContractRosterEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="花名册记录不存在")
    old_end = entry.contract_end_raw
    data = _prepare_entry_data(payload.data, dict(entry.data or {}))
    derived = derive_entry_fields(data)
    for key, value in derived.items():
        setattr(entry, key, value)
    entry.updated_at = datetime.utcnow()
    db.commit()
    log_operation(db, current_user["id"], "update_contract_roster", "contract_reminder", entry.id, {
        "name": entry.name,
        "old_contract_end_time": old_end,
        "new_contract_end_time": entry.contract_end_raw,
    })
    return {"id": entry.id}


@router.post("/entries/{entry_id}/reminder-mark/cancel")
def cancel_entry_reminder_mark(
    entry_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.maintain")
    entry = db.query(ContractRosterEntry).filter(ContractRosterEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="花名册记录不存在")
    today = _today(db)
    try:
        result = cancel_reminder_mark(db, entry, today, current_user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    log_operation(db, current_user["id"], "cancel_contract_reminder_mark", "contract_reminder", entry.id, {
        "name": entry.name,
        "delivery_id": result["delivery_id"],
        "trigger_type": result["trigger_type"],
        "threshold_days": result["threshold_days"],
        "contract_end_date": result["contract_end_date"],
    })
    return {"message": "已取消推送标记，下次检查或定时执行时会再次推送", **result}


@router.delete("/entries/{entry_id}")
def delete_entry(
    entry_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.maintain")
    entry = db.query(ContractRosterEntry).filter(ContractRosterEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="花名册记录不存在")
    name = entry.name
    db.delete(entry)
    db.commit()
    log_operation(db, current_user["id"], "delete_contract_roster", "contract_reminder", entry_id, {"name": name})
    return {"message": "删除成功"}


def _read_upload(content: bytes, filename: str | None):
    if filename and not filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="仅支持 .xlsx 格式，请使用指定模板上传")
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件不能超过 20MB")
    try:
        return parse_roster_workbook(content)
    except TemplateFormatError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/import/preview")
async def preview_import(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.upload")
    content = await file.read()
    parsed = _read_upload(content, file.filename)
    thresholds = list(get_settings_row(db).advance_days or DEFAULT_ADVANCE_DAYS)
    today = _today(db)
    preview_rows = []
    for row in parsed["rows"][:20]:
        data = row["data"]
        kind, end_date, raw = parse_contract_end(data.get("contract_end_time"))
        days = (end_date - today).days if end_date else None
        preview_rows.append({
            "row": row["source_row"],
            "name": data.get("name"),
            "department": data.get("department"),
            "position_level": data.get("position_level"),
            "contract_end_time": raw,
            "contract_kind": kind,
            "days_remaining": days,
            "will_remind": bool(end_date and (days < 0 or days <= max(thresholds))),
        })
    return {
        "filename": file.filename,
        "total_rows": parsed["total_rows"],
        "valid_rows": parsed["valid_rows"],
        "skipped_rows": parsed["skipped_rows"],
        "warning_rows": parsed["warning_rows"],
        "errors": parsed["errors"],
        "warnings": parsed["warnings"],
        "preview": preview_rows,
    }


@router.post("/import")
async def import_roster(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.upload")
    content = await file.read()
    parsed = _read_upload(content, file.filename)
    if parsed["valid_rows"] == 0:
        raise HTTPException(status_code=400, detail="没有可导入的有效数据，请检查文件模板和数据")

    batch = ContractRosterImport(
        filename=file.filename or "contract_roster.xlsx",
        imported_by=current_user["id"],
        total_rows=parsed["total_rows"],
        imported_rows=parsed["valid_rows"],
        skipped_rows=parsed["skipped_rows"],
        warning_rows=parsed["warning_rows"],
        errors=parsed["errors"],
        warnings=parsed["warnings"],
    )
    db.add(batch)
    db.flush()

    try:
        db.query(ContractRosterEntry).delete(synchronize_session=False)
        for row in parsed["rows"]:
            derived = derive_entry_fields(row["data"])
            db.add(ContractRosterEntry(
                **derived,
                import_batch_id=batch.id,
                source_row=row["source_row"],
                created_by=current_user["id"],
            ))
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(batch)
    log_operation(db, current_user["id"], "import_contract_roster", "contract_reminder", batch.id, {
        "filename": batch.filename,
        "total_rows": batch.total_rows,
        "imported_rows": batch.imported_rows,
        "skipped_rows": batch.skipped_rows,
        "warning_rows": batch.warning_rows,
    })
    return {
        "id": batch.id,
        "filename": batch.filename,
        "total_rows": batch.total_rows,
        "imported_rows": batch.imported_rows,
        "skipped_rows": batch.skipped_rows,
        "warning_rows": batch.warning_rows,
        "errors": (batch.errors or [])[:20],
        "warnings": (batch.warnings or [])[:20],
    }


@router.get("/export")
def export_roster(
    search: Optional[str] = None,
    city: Optional[str] = None,
    department: Optional[str] = None,
    position: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_order: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.export")
    today = _today(db)
    query = _apply_filters(
        db.query(ContractRosterEntry), search=search, city=city, department=department,
        position=position, status=status, today=today,
    )
    entries = _apply_sort(query, sort_by, sort_order).all()
    content = export_roster_workbook(entries)
    filename = f"客服在职花名册_{datetime.now().strftime('%Y%m%d%H%M%S')}.xlsx"
    log_operation(db, current_user["id"], "export_contract_roster", "contract_reminder", None, {
        "count": len(entries),
        "filters": {
            "search": search, "city": city, "department": department,
            "position": position, "status": status,
            "sort_by": sort_by, "sort_order": sort_order,
        },
    })
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}; filename=contract_roster.xlsx",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get("/settings")
def get_reminder_settings(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.view")
    return serialize_settings(get_settings_row(db))


@router.put("/settings")
def update_reminder_settings(
    payload: SettingsPayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.settings")
    setting = get_settings_row(db)
    try:
        days = normalize_advance_days(payload.advance_days)
        send_time = validate_send_time(payload.send_time)
        content = validate_content_template(payload.content_template)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.message_type not in {"text", "markdown"}:
        raise HTTPException(status_code=400, detail="消息类型仅支持 text 或 markdown")
    if payload.clear_webhook:
        setting.webhook_url_encrypted = None
        setting.webhook_url_masked = None
    elif payload.webhook_url is not None:
        try:
            set_webhook(setting, payload.webhook_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.enabled and not setting.webhook_url_encrypted:
        raise HTTPException(status_code=400, detail="启用定时提醒前请先配置并保存企业微信 Webhook")
    setting.enabled = bool(payload.enabled)
    setting.advance_days = days
    setting.send_time = send_time
    setting.message_type = payload.message_type
    setting.title = (payload.title or "").strip()[:200]
    setting.content_template = content
    setting.updated_by = current_user["id"]
    db.commit()
    log_operation(db, current_user["id"], "update_contract_reminder_settings", "contract_reminder", setting.id, {
        "enabled": setting.enabled,
        "advance_days": days,
        "send_time": send_time,
        "message_type": setting.message_type,
        "webhook_changed": payload.webhook_url is not None or payload.clear_webhook,
    })
    return serialize_settings(setting)


@router.post("/settings/test")
def test_reminder_webhook(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.test")
    setting = get_settings_row(db)
    try:
        content = send_test_message(setting)
    except Exception as exc:
        log_operation(db, current_user["id"], "test_contract_reminder_webhook", "contract_reminder", setting.id, {
            "success": False, "error": str(exc)[:500],
        })
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log_operation(db, current_user["id"], "test_contract_reminder_webhook", "contract_reminder", setting.id, {
        "success": True,
    })
    return {"message": "测试消息已发送，请到企业微信群查看", "content": content}


@router.post("/run-now")
def run_reminders_now(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.test")
    result = run_due_reminders(db, trigger="manual", user_id=current_user["id"], force=True)
    log_operation(db, current_user["id"], "run_contract_reminder_now", "contract_reminder", result.get("run_id"), {
        "status": result.get("status"),
        "total": result.get("total", 0),
        "sent": result.get("sent", 0),
        "failed": result.get("failed", 0),
        "skipped": result.get("skipped", 0),
    })
    return result


@router.get("/stats")
def get_stats(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.view")
    setting = get_settings_row(db)
    today = _today(db)
    thresholds = list(setting.advance_days or DEFAULT_ADVANCE_DAYS)
    entries = db.query(ContractRosterEntry).all()

    cards = {
        "total": len(entries),
        "fixed": 0,
        "long_term": 0,
        "invalid": 0,
        "blank": 0,
        "expired": 0,
        "due_7": 0,
        "due_30": 0,
        "due_60": 0,
        "eligible": 0,
    }
    buckets = [
        {"key": "expired", "label": "已到期", "count": 0},
        {"key": "0_30", "label": "30天内", "count": 0},
        {"key": "31_60", "label": "31-60天", "count": 0},
        {"key": "61_90", "label": "61-90天", "count": 0},
        {"key": "over_90", "label": "90天以上", "count": 0},
        {"key": "long_term", "label": "长期合约", "count": 0},
        {"key": "invalid", "label": "日期异常/未填写", "count": 0},
    ]
    bucket_by_key = {item["key"]: item for item in buckets}
    by_department: dict[str, int] = {}
    by_city: dict[str, int] = {}
    monthly: dict[str, int] = {}
    current_month_start = today.replace(day=1)
    month_keys = []
    cursor = current_month_start
    for _ in range(12):
        month_keys.append(cursor.strftime("%Y-%m"))
        cursor = (cursor + timedelta(days=32)).replace(day=1)
    for key in month_keys:
        monthly[key] = 0

    for entry in entries:
        dept = entry.department or "未填写"
        city = entry.city or "未填写"
        by_department[dept] = by_department.get(dept, 0) + 1
        by_city[city] = by_city.get(city, 0) + 1
        if entry.contract_kind == "open_ended":
            cards["long_term"] += 1
            bucket_by_key["long_term"]["count"] += 1
            continue
        if entry.contract_kind in {"invalid", "blank"} or not entry.contract_end_date:
            if entry.contract_kind == "invalid":
                cards["invalid"] += 1
            else:
                cards["blank"] += 1
            bucket_by_key["invalid"]["count"] += 1
            continue
        cards["fixed"] += 1
        days = (entry.contract_end_date - today).days
        if days < 0:
            cards["expired"] += 1
            cards["eligible"] += 1
            bucket_by_key["expired"]["count"] += 1
        else:
            if days <= 7:
                cards["due_7"] += 1
            if days <= 30:
                cards["due_30"] += 1
            if days <= 60:
                cards["due_60"] += 1
            if days <= max(thresholds):
                cards["eligible"] += 1
            if days <= 30:
                bucket_by_key["0_30"]["count"] += 1
            elif days <= 60:
                bucket_by_key["31_60"]["count"] += 1
            elif days <= 90:
                bucket_by_key["61_90"]["count"] += 1
            else:
                bucket_by_key["over_90"]["count"] += 1
        if days >= 0:
            month_key = entry.contract_end_date.strftime("%Y-%m")
            if month_key in monthly:
                monthly[month_key] += 1

    delivery_totals = db.query(
        ContractReminderDelivery.status, func.count(ContractReminderDelivery.id)
    ).group_by(ContractReminderDelivery.status).all()
    delivery_summary = {"sent": 0, "failed": 0, "pending": 0}
    for status_value, count in delivery_totals:
        if status_value in delivery_summary:
            delivery_summary[status_value] = count

    start_date = today - timedelta(days=29)
    delivery_rows = db.query(
        ContractReminderDelivery.reminder_date,
        ContractReminderDelivery.status,
        func.count(ContractReminderDelivery.id),
    ).filter(ContractReminderDelivery.reminder_date >= start_date).group_by(
        ContractReminderDelivery.reminder_date, ContractReminderDelivery.status
    ).all()
    delivery_trend_map: dict[str, dict[str, int]] = {}
    for offset in range(30):
        key = (start_date + timedelta(days=offset)).isoformat()
        delivery_trend_map[key] = {"date": key, "sent": 0, "failed": 0}
    for day_value, status_value, count in delivery_rows:
        key = day_value.isoformat() if day_value else None
        if key in delivery_trend_map and status_value in {"sent", "failed"}:
            delivery_trend_map[key][status_value] = count

    operation_rows = db.query(
        func.date(OperationLog.created_at), func.count(OperationLog.id)
    ).filter(
        OperationLog.target_table == "contract_reminder",
        OperationLog.created_at >= datetime.combine(start_date, datetime.min.time()),
    ).group_by(func.date(OperationLog.created_at)).all()
    operation_map = {key: 0 for key in delivery_trend_map}
    for day_value, count in operation_rows:
        key = day_value.isoformat() if hasattr(day_value, "isoformat") else str(day_value)
        if key in operation_map:
            operation_map[key] = count

    last_run = db.query(ContractReminderRun).order_by(ContractReminderRun.id.desc()).first()
    return {
        "today": today.isoformat(),
        "thresholds": thresholds,
        "cards": cards,
        "expiry_buckets": buckets,
        "monthly_expiry": [{"month": key, "count": monthly[key]} for key in month_keys],
        "by_department": [
            {"name": name, "count": count}
            for name, count in sorted(by_department.items(), key=lambda item: (-item[1], item[0]))[:12]
        ],
        "by_city": [
            {"name": name, "count": count}
            for name, count in sorted(by_city.items(), key=lambda item: (-item[1], item[0]))[:12]
        ],
        "delivery_summary": delivery_summary,
        "delivery_trend": list(delivery_trend_map.values()),
        "operation_trend": [{"date": key, "count": operation_map[key]} for key in sorted(operation_map)],
        "last_run": {
            "id": last_run.id,
            "trigger": last_run.trigger,
            "run_date": last_run.run_date.isoformat() if last_run.run_date else None,
            "status": last_run.status,
            "total": last_run.total,
            "sent": last_run.sent,
            "failed": last_run.failed,
            "skipped": last_run.skipped,
            "message": last_run.message,
            "started_at": last_run.started_at.isoformat() if last_run.started_at else None,
            "finished_at": last_run.finished_at.isoformat() if last_run.finished_at else None,
        } if last_run else None,
        "settings": serialize_settings(setting),
    }


@router.get("/deliveries")
def list_deliveries(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=200),
    status: Optional[str] = None,
    search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.logs")
    setting = get_settings_row(db)
    tz_name = setting.timezone or "Asia/Shanghai"
    query = db.query(ContractReminderDelivery)
    if status == "cancelled":
        query = query.filter(
            ContractReminderDelivery.status == "sent",
            ContractReminderDelivery.cancelled_at.isnot(None),
        )
    elif status:
        query = query.filter(ContractReminderDelivery.status == status)
    if search:
        query = query.filter(ContractReminderDelivery.name.ilike(f"%{search.strip()}%"))
    if date_from:
        parsed_from = parse_iso_date(date_from)
        if not parsed_from:
            raise HTTPException(status_code=400, detail="开始日期格式应为 YYYY-MM-DD")
        query = query.filter(ContractReminderDelivery.reminder_date >= parsed_from)
    if date_to:
        parsed_to = parse_iso_date(date_to)
        if not parsed_to:
            raise HTTPException(status_code=400, detail="结束日期格式应为 YYYY-MM-DD")
        query = query.filter(ContractReminderDelivery.reminder_date <= parsed_to)
    total = query.count()
    rows = query.order_by(ContractReminderDelivery.id.desc()).offset((page - 1) * limit).limit(limit).all()
    return {
        "total": total,
        "items": [{
            "id": row.id,
            "run_id": row.run_id,
            "entry_id": row.entry_id,
            "name": row.name,
            "department": row.department,
            "position_level": row.position_level,
            "contract_end_date": row.contract_end_date.isoformat() if row.contract_end_date else None,
            "trigger_type": row.trigger_type,
            "threshold_days": row.threshold_days,
            "reminder_date": row.reminder_date.isoformat() if row.reminder_date else None,
            "status": row.status,
            "mark_status": "cancelled" if row.cancelled_at else row.status,
            "error": row.error,
            "attempts": row.attempts,
            "sent_at": row.sent_at.isoformat() if row.sent_at else None,
            "sent_at_display": format_local_datetime(row.sent_at, tz_name),
            "cancelled_at": row.cancelled_at.isoformat() if row.cancelled_at else None,
            "cancelled_at_display": format_local_datetime(row.cancelled_at, tz_name),
            "cancelled_by": row.cancelled_by,
            "content": row.content,
        } for row in rows],
    }


@router.get("/audit-logs")
def list_audit_logs(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "contract_reminders.logs")
    query = db.query(OperationLog).filter(OperationLog.target_table == "contract_reminder")
    total = query.count()
    rows = query.order_by(OperationLog.id.desc()).offset((page - 1) * limit).limit(limit).all()
    user_ids = {row.user_id for row in rows if row.user_id}
    users = {user.id: user.display_name or user.username for user in db.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}
    return {
        "total": total,
        "items": [{
            "id": row.id,
            "user_id": row.user_id,
            "user_name": users.get(row.user_id, "系统"),
            "operation_type": row.operation_type,
            "target_id": row.target_id,
            "details": row.details,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        } for row in rows],
    }
