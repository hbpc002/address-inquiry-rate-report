import csv
import io
import json
import uuid
from calendar import monthrange
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import load_workbook
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.data_scope import require_all_scope
from app.core.security import get_current_user, require_any_permission, require_permission
from app.models.app_config import AppConfig
from app.models.cross_marketing_daily import CrossMarketingDaily
from app.models.database import get_db
from app.utils.logger import log_operation

router = APIRouter(prefix="/api/cross-marketing", tags=["交叉营销日报"])

TARGETS_KEY = "cross_marketing_targets"
DEFAULT_TARGETS = {"daily_target": 3287, "conversion_rate": 15.21}
METRIC_FIELDS = [
    "online_direct",
    "package_change",
    "broadband_new",
    "mobile_new",
    "terminal",
    "cloud_product",
    "downgrade_retention",
    "business_volume",
    "user_count",
]
COLUMN_TARGETS = {
    "online_direct": ("客服发展量合计", "叠加包"),
    "package_change": ("客服发展量合计", "套餐变更"),
    "broadband_new": ("客服发展量合计", "宽带新装"),
    "mobile_new": ("客服发展量合计", "移网新装"),
    "terminal": ("客服发展量合计", "终端"),
    "cloud_product": ("客服发展量合计", "云智产品"),
    "user_count": ("通报指标", "用户量", "来话"),
}


class TargetsIn(BaseModel):
    daily_target: int = Field(..., ge=0)
    conversion_rate: float = Field(..., ge=0, le=100)


def _get_targets(db: Session) -> Dict[str, Any]:
    rec = db.query(AppConfig).filter(AppConfig.key == TARGETS_KEY).first()
    data = dict(DEFAULT_TARGETS)
    if rec and rec.value:
        try:
            stored = json.loads(rec.value)
            if isinstance(stored, dict):
                if stored.get("daily_target") is not None:
                    data["daily_target"] = max(0, int(stored["daily_target"]))
                if stored.get("conversion_rate") is not None:
                    data["conversion_rate"] = max(0.0, min(100.0, float(stored["conversion_rate"])))
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return data


def _set_targets(db: Session, data: Dict[str, Any]):
    rec = db.query(AppConfig).filter(AppConfig.key == TARGETS_KEY).first()
    serialized = json.dumps(data, ensure_ascii=False)
    if rec:
        rec.value = serialized
    else:
        db.add(AppConfig(key=TARGETS_KEY, value=serialized))


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\ufeff", "").strip()


def _compact_path(values: List[Any]) -> Tuple[str, ...]:
    result: List[str] = []
    for value in values:
        label = _cell_text(value)
        if label and (not result or result[-1] != label):
            result.append(label)
    return tuple(result)


def _to_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _cell_text(value)
    if not text:
        return None
    text = text[:10]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _to_int(value: Any) -> int:
    text = _cell_text(value)
    if not text:
        return 0
    try:
        return int(round(float(text.replace(",", "").replace("，", ""))))
    except (TypeError, ValueError):
        return 0


def _header_paths(ws, header_rows: List[int]) -> Dict[int, Tuple[str, ...]]:
    filled: Dict[Tuple[int, int], Any] = {}
    first_row, last_row = header_rows[0], header_rows[-1]
    for row in header_rows:
        for col in range(1, ws.max_column + 1):
            filled[(row, col)] = ws.cell(row, col).value
    for merged in ws.merged_cells.ranges:
        if merged.max_row < first_row or merged.min_row > last_row:
            continue
        value = ws.cell(merged.min_row, merged.min_col).value
        for row in range(max(first_row, merged.min_row), min(last_row, merged.max_row) + 1):
            for col in range(merged.min_col, merged.max_col + 1):
                filled[(row, col)] = value
    return {
        col: _compact_path([filled.get((row, col)) for row in header_rows])
        for col in range(1, ws.max_column + 1)
    }


def _find_column(paths: Dict[int, Tuple[str, ...]], target: Tuple[str, ...], label: str) -> int:
    for col, path in paths.items():
        if path == target:
            return col
    raise HTTPException(status_code=400, detail=f"未找到必需列：{' - '.join(target)}（{label}）")


def _find_header_top(ws) -> int:
    for row in range(1, min(ws.max_row, 20) + 1):
        labels = {_cell_text(ws.cell(row, col).value) for col in range(1, min(ws.max_column, 10) + 1)}
        if "地市名称" in labels and "受理渠道" in labels:
            return row
    raise HTTPException(status_code=400, detail="未找到包含“地市名称/受理渠道”的表头")


def _find_data_start(ws, header_top: int) -> int:
    for row in range(header_top + 1, min(ws.max_row, header_top + 20) + 1):
        if _to_date(ws.cell(row, 1).value):
            return row
    raise HTTPException(status_code=400, detail="未找到日报数据行")


def _parse_workbook(content: bytes) -> Dict[str, Any]:
    try:
        workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"无法读取Excel文件：{exc}") from exc

    ws = workbook.active
    header_top = _find_header_top(ws)
    data_start = _find_data_start(ws, header_top)
    paths = _header_paths(ws, list(range(header_top, data_start)))

    city_col = _find_column(paths, ("地市名称",), "地市名称")
    channel_col = _find_column(paths, ("受理渠道",), "受理渠道")
    metric_cols = {
        key: _find_column(paths, target, key)
        for key, target in COLUMN_TARGETS.items()
    }

    total_row = None
    for row in range(data_start, ws.max_row + 1):
        if (
            _cell_text(ws.cell(row, city_col).value) == "合计"
            and _cell_text(ws.cell(row, channel_col).value) == "合计"
        ):
            total_row = row
            break
    if total_row is None:
        raise HTTPException(status_code=400, detail="未找到地市=合计且受理渠道=合计的汇总行")

    report_date = (
        _to_date(ws.cell(1, 2).value)
        or _to_date(ws.cell(total_row, 1).value)
    )
    if report_date is None:
        raise HTTPException(status_code=400, detail="未找到统计日期")

    values = {
        key: _to_int(ws.cell(total_row, col).value)
        for key, col in metric_cols.items()
    }
    values["downgrade_retention"] = 0
    values["business_volume"] = sum(
        values[key] for key in (
            "online_direct",
            "package_change",
            "broadband_new",
            "mobile_new",
            "terminal",
            "cloud_product",
        )
    )

    return {
        "report_date": report_date,
        "province": _cell_text(ws.cell(total_row, 2).value),
        **values,
    }


@router.post("/import", response_model=dict)
def import_cross_marketing(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "marketing.upload")
    content = file.file.read()
    parsed = _parse_workbook(content)
    batch = uuid.uuid4().hex[:8]
    record = (
        db.query(CrossMarketingDaily)
        .filter(CrossMarketingDaily.report_date == parsed["report_date"])
        .first()
    )
    overwritten = record is not None
    if record is None:
        record = CrossMarketingDaily(report_date=parsed["report_date"])
        db.add(record)
    for key, value in parsed.items():
        if key != "report_date":
            setattr(record, key, value)
    record.source_filename = (file.filename or "")[:255]
    record.import_batch = batch
    db.commit()
    db.refresh(record)
    log_operation(
        db,
        current_user["id"],
        "import_cross_marketing_daily",
        "marketing",
        record.id,
        {
            "date": record.report_date.isoformat(),
            "batch": batch,
            "overwritten": overwritten,
            "filename": record.source_filename,
        },
    )
    return {
        "date": record.report_date.isoformat(),
        "batch": batch,
        "count": 1,
        "overwritten": overwritten,
        "filename": record.source_filename,
        "data": {key: getattr(record, key) for key in METRIC_FIELDS},
    }


def _month_range(year_month: Optional[str]) -> Tuple[str, date, date]:
    if not year_month:
        today = date.today()
        year_month = f"{today.year:04d}-{today.month:02d}"
    try:
        start = datetime.strptime(year_month, "%Y-%m")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="月份格式应为 YYYY-MM") from exc
    first = start.date().replace(day=1)
    last = first.replace(day=monthrange(first.year, first.month)[1])
    return f"{first.year:04d}-{first.month:02d}", first, last


def _completion(value: Optional[int], target: float) -> Optional[float]:
    if value is None or not target:
        return None
    return round(value / target * 100, 2)


def _conversion_completion(
    business_volume: Optional[int],
    user_count: Optional[int],
    conversion_rate: float,
) -> Optional[float]:
    if not user_count or not conversion_rate:
        return None
    target = user_count * conversion_rate / 100
    return _completion(business_volume, target)


def _daily_delta(record: CrossMarketingDaily, previous: Optional[CrossMarketingDaily]) -> Optional[Dict[str, int]]:
    if previous is None:
        return None
    return {
        key: int(getattr(record, key) or 0) - int(getattr(previous, key) or 0)
        for key in METRIC_FIELDS
    }


def _build_report(db: Session, year_month: Optional[str]) -> Dict[str, Any]:
    month, first, last = _month_range(year_month)
    records = (
        db.query(CrossMarketingDaily)
        .filter(CrossMarketingDaily.report_date >= first)
        .filter(CrossMarketingDaily.report_date <= last)
        .order_by(CrossMarketingDaily.report_date)
        .all()
    )
    by_date = {record.report_date: record for record in records}
    targets = _get_targets(db)
    latest = records[-1] if records else None
    missing_previous: List[str] = []
    days: List[Dict[str, Any]] = []

    current = first
    while current <= last:
        record = by_date.get(current)
        if record is None:
            days.append({
                "date": current.isoformat(),
                "imported": False,
                "has_daily": False,
                **{key: None for key in METRIC_FIELDS},
                "completion": None,
            })
        else:
            if current.day == 1:
                daily = {key: int(getattr(record, key) or 0) for key in METRIC_FIELDS}
            else:
                daily = _daily_delta(record, by_date.get(current - timedelta(days=1)))
            if daily is None:
                missing_previous.append(current.isoformat())
            business_volume = daily.get("business_volume") if daily else None
            days.append({
                "date": current.isoformat(),
                "imported": True,
                "has_daily": daily is not None,
                **{
                    key: daily.get(key) if daily else None
                    for key in METRIC_FIELDS
                },
                "completion": _completion(business_volume, targets["daily_target"]),
            })
        current += timedelta(days=1)

    if latest is None:
        total = {
            "date": "合计",
            "imported": False,
            "has_daily": False,
            **{key: 0 for key in METRIC_FIELDS},
            "completion": None,
        }
        latest_import_date = None
    else:
        total = {
            "date": "合计",
            "imported": True,
            "has_daily": True,
            **{key: int(getattr(latest, key) or 0) for key in METRIC_FIELDS},
            "completion": _conversion_completion(
                int(latest.business_volume or 0),
                int(latest.user_count or 0),
                targets["conversion_rate"],
            ),
        }
        latest_import_date = latest.report_date.isoformat()

    return {
        "year_month": month,
        "targets": targets,
        "days": days,
        "total": total,
        "latest_import_date": latest_import_date,
        "record_count": len(records),
        "missing_previous_dates": missing_previous,
    }


@router.get("/report", response_model=dict)
def get_cross_marketing_report(
    year_month: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "cross_marketing_report.view")
    return _build_report(db, year_month)


def _format_value(value: Any) -> Any:
    return "" if value is None else value


@router.get("/report/export")
def export_cross_marketing_report(
    year_month: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "cross_marketing_report.export")
    report = _build_report(db, year_month)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "日期", "线上直办", "套餐变更", "宽带新装", "移网新装", "终端", "云智产品",
        "降套维系", "业务办理量", "用户数", "完成时序",
    ])
    for row in report["days"] + [report["total"]]:
        completion = row.get("completion")
        writer.writerow([
            row["date"],
            *[_format_value(row.get(key)) for key in METRIC_FIELDS],
            "" if completion is None else f"{completion:.2f}%",
        ])
    filename = f"交叉营销日报_{report['year_month']}.csv"
    encoded = quote(filename)
    log_operation(
        db,
        current_user["id"],
        "export_cross_marketing_daily",
        "marketing",
        None,
        {"year_month": report["year_month"]},
    )
    return StreamingResponse(
        iter(["\ufeff" + output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


@router.get("/targets", response_model=dict)
def get_cross_marketing_targets(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_any_permission(current_user, ["cross_marketing_report.view", "marketing_settings.view"])
    return _get_targets(db)


@router.put("/targets", response_model=dict)
def update_cross_marketing_targets(
    body: TargetsIn,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "marketing_settings.edit")
    require_all_scope(current_user, "仅全部数据权限的账号可修改交叉营销设置", "marketing")
    data = {
        "daily_target": int(body.daily_target),
        "conversion_rate": float(body.conversion_rate),
    }
    _set_targets(db, data)
    db.commit()
    log_operation(
        db,
        current_user["id"],
        "update_cross_marketing_targets",
        "marketing",
        None,
        data,
    )
    return data
