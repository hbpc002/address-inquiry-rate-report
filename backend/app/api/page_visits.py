import csv
import io
import json
from datetime import date, datetime, time as dt_time, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.core.security import check_permission, get_current_user, require_permission
from app.models.app_config import AppConfig
from app.models.click_event import ClickEvent
from app.models.database import get_db
from app.models.page_visit import PageVisit
from app.models.role import Role
from app.models.user import User

router = APIRouter(prefix="/api/visits", tags=["访问统计"])

IDLE_TIMEOUT = timedelta(minutes=30)
MAX_PAGE_SIZE = 200
MAX_CLICK_BATCH = 200
ACCESS_STATS_HIDE_LIST_KEY = "access_stats_hide_list"
MAX_EXPORT_ROWS = 20000
MAX_TREND_BUCKETS = 1500
TREND_GRANULARITIES = ("auto", "day", "hour", "minute")


def _clean_text(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("\x00", "")
    return value


def _clean_json(value: Any, seen: Optional[set[int]] = None) -> Any:
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        seen = seen if seen is not None else set()
        if id(value) in seen:
            return {}
        seen.add(id(value))
        try:
            return {
                _clean_text(key) if isinstance(key, str) else key: _clean_json(item, seen)
                for key, item in value.items()
            }
        finally:
            seen.discard(id(value))
    if isinstance(value, (list, tuple)):
        seen = seen if seen is not None else set()
        if id(value) in seen:
            return []
        seen.add(id(value))
        try:
            return [_clean_json(item, seen) for item in value]
        finally:
            seen.discard(id(value))
    return value


class VisitEnterRequest(BaseModel):
    session_id: str
    page_key: str
    page_path: Optional[str] = None
    page_title: Optional[str] = None
    tab_key: Optional[str] = None
    tab_title: Optional[str] = None


class VisitUpdateRequest(BaseModel):
    tab_key: Optional[str] = None
    tab_title: Optional[str] = None


class ClickEventIn(BaseModel):
    session_id: Optional[str] = None
    visit_id: Optional[int] = None
    page_key: Optional[str] = None
    page_path: Optional[str] = None
    page_title: Optional[str] = None
    tab_key: Optional[str] = None
    tab_title: Optional[str] = None
    event_key: str
    event_label: Optional[str] = None
    event_context: Optional[Any] = None
    event_type: Optional[str] = "click"


class ClickBatchRequest(BaseModel):
    events: list[ClickEventIn]


class AccessStatsHideListRequest(BaseModel):
    role_ids: list[int] = []
    user_ids: list[int] = []


def _parse_dt(value: Optional[str], end_of_day: bool = False) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        raw = str(value).strip()
        if not raw:
            return None
        if len(raw) == 10:
            try:
                d = date.fromisoformat(raw)
            except ValueError:
                raise HTTPException(status_code=400, detail="时间格式不正确")
            return datetime.combine(d, dt_time.max if end_of_day else dt_time.min)
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(status_code=400, detail="时间格式不正确")
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def _snapshot(current_user: dict) -> dict:
    return {
        "user_id": current_user["id"],
        "username": _clean_text(current_user.get("username") or ""),
        "display_name": _clean_text(current_user.get("display_name")),
        "system_role": _clean_text(current_user.get("role")),
    }


def _calc_duration(enter_at: Optional[datetime], last_seen_at: Optional[datetime], now: datetime) -> int:
    if not enter_at:
        return 0
    last_seen = last_seen_at or enter_at
    effective_end = min(now, last_seen + IDLE_TIMEOUT)
    if effective_end < enter_at:
        return 0
    return int((effective_end - enter_at).total_seconds())


def _duration_expr(now: Optional[datetime] = None):
    now = now or datetime.now()
    live_end = func.least(
        now,
        func.coalesce(PageVisit.last_seen_at, PageVisit.enter_at) + IDLE_TIMEOUT,
    )
    live_seconds = func.greatest(0, func.extract("epoch", live_end - PageVisit.enter_at))
    return case(
        (PageVisit.leave_at.is_(None), live_seconds),
        else_=func.coalesce(PageVisit.duration_seconds, 0),
    )


def _close_stale_visits(db: Session, now: Optional[datetime] = None) -> None:
    now = now or datetime.now()
    cutoff = now - IDLE_TIMEOUT
    rows = (
        db.query(PageVisit)
        .filter(PageVisit.leave_at.is_(None), PageVisit.last_seen_at < cutoff)
        .all()
    )
    if not rows:
        return
    for visit in rows:
        end = visit.last_seen_at or visit.enter_at or now
        visit.leave_at = end
        visit.duration_seconds = max(0, int((end - visit.enter_at).total_seconds())) if visit.enter_at else 0
    db.commit()


def _require_access_view(current_user: dict) -> None:
    require_permission(current_user, "access_stats.view")


def _require_access(current_user: dict, action: str) -> None:
    _require_access_view(current_user)
    require_permission(current_user, f"access_stats.{action}")


def _can_view_all(current_user: dict) -> bool:
    return check_permission(current_user, "access_stats.view_all")


def _is_admin_user(current_user: dict) -> bool:
    return bool(current_user.get("is_system") or current_user.get("role") == "admin")


def _admin_user_ids(db: Session) -> set[int]:
    rows = (
        db.query(User.id)
        .outerjoin(Role, User.role_id == Role.id)
        .filter(or_(User.role == "admin", Role.is_system.is_(True)))
        .all()
    )
    return {row[0] for row in rows}


def _read_hide_list(db: Session) -> dict:
    result = {"role_ids": [], "user_ids": []}
    rec = db.query(AppConfig).filter(AppConfig.key == ACCESS_STATS_HIDE_LIST_KEY).first()
    if not rec or not rec.value:
        return result
    try:
        stored = json.loads(rec.value)
    except Exception:
        return result
    if not isinstance(stored, dict):
        return result
    for key in ("role_ids", "user_ids"):
        values = stored.get(key)
        if not isinstance(values, list):
            continue
        cleaned = []
        for item in values:
            try:
                value = int(item)
            except (TypeError, ValueError):
                continue
            if value not in cleaned:
                cleaned.append(value)
        result[key] = cleaned
    return result


def _hidden_user_ids(db: Session) -> set[int]:
    config = _read_hide_list(db)
    hidden = _admin_user_ids(db)
    role_ids = config["role_ids"]
    if role_ids:
        role_names = [
            row[0]
            for row in db.query(Role.name).filter(Role.id.in_(role_ids)).all()
            if row[0]
        ]
        conditions = [User.role_id.in_(role_ids)]
        if role_names:
            conditions.append(User.role.in_(role_names))
        rows = db.query(User.id).filter(or_(*conditions)).all()
        hidden.update(row[0] for row in rows)
    if config["user_ids"]:
        hidden.update(config["user_ids"])
    return hidden


def _load_scope_config(current_user: dict) -> dict:
    config = current_user.get("data_scope_config") or {}
    if isinstance(config, str):
        try:
            config = json.loads(config) if config else {}
        except Exception:
            config = {}
    return config if isinstance(config, dict) else {}


def _allowed_page_keys(current_user: dict) -> Optional[list]:
    if current_user.get("is_system") or current_user.get("role") == "admin":
        return None
    pages = _load_scope_config(current_user).get("access_stats_pages")
    if not isinstance(pages, list):
        return None
    cleaned = []
    for item in pages:
        value = str(item or "").strip().lower()
        if value and value not in cleaned:
            cleaned.append(value)
    return cleaned or None


def _apply_page_scope(query, model, current_user: dict):
    allowed = _allowed_page_keys(current_user)
    if allowed:
        query = query.filter(func.lower(model.page_key).in_(allowed))
    return query


def _apply_scope(query, model, current_user: dict, db: Session):
    if not _can_view_all(current_user):
        return query.filter(model.user_id == current_user["id"])
    if _is_admin_user(current_user):
        return query
    hidden = _hidden_user_ids(db)
    if hidden:
        query = query.filter(
            or_(model.user_id == current_user["id"], ~model.user_id.in_(hidden))
        )
    return query


def _apply_visit_filters(
    query,
    start_at: Optional[datetime],
    end_at: Optional[datetime],
    user_id: Optional[int],
    system_role: Optional[str],
    page_key: Optional[str],
    tab_key: Optional[str],
    keyword: Optional[str],
):
    if start_at:
        query = query.filter(PageVisit.enter_at >= start_at)
    if end_at:
        query = query.filter(PageVisit.enter_at <= end_at)
    if user_id:
        query = query.filter(PageVisit.user_id == user_id)
    if system_role:
        query = query.filter(PageVisit.system_role == system_role)
    if page_key:
        query = query.filter(PageVisit.page_key == page_key)
    if tab_key:
        query = query.filter(PageVisit.tab_key == tab_key)
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(
            or_(
                PageVisit.username.like(like),
                PageVisit.display_name.like(like),
                PageVisit.page_title.like(like),
                PageVisit.tab_title.like(like),
            )
        )
    return query


def _apply_click_filters(
    query,
    start_at: Optional[datetime],
    end_at: Optional[datetime],
    user_id: Optional[int],
    system_role: Optional[str],
    page_key: Optional[str],
    tab_key: Optional[str],
    event_key: Optional[str],
    keyword: Optional[str],
):
    if start_at:
        query = query.filter(ClickEvent.event_time >= start_at)
    if end_at:
        query = query.filter(ClickEvent.event_time <= end_at)
    if user_id:
        query = query.filter(ClickEvent.user_id == user_id)
    if system_role:
        query = query.filter(ClickEvent.system_role == system_role)
    if page_key:
        query = query.filter(ClickEvent.page_key == page_key)
    if tab_key:
        query = query.filter(ClickEvent.tab_key == tab_key)
    if event_key:
        query = query.filter(ClickEvent.event_key == event_key)
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(
            or_(
                ClickEvent.username.like(like),
                ClickEvent.display_name.like(like),
                ClickEvent.page_title.like(like),
                ClickEvent.tab_title.like(like),
                ClickEvent.event_key.like(like),
                ClickEvent.event_label.like(like),
            )
        )
    return query


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _visit_totals(query) -> dict:
    total_visits = query.count()
    unique_users = (
        query.with_entities(func.count(func.distinct(PageVisit.user_id))).scalar() or 0
    )
    avg_duration = (
        query.with_entities(func.avg(PageVisit.duration_seconds)).scalar() or 0
    )
    page_count = (
        query.with_entities(func.count(func.distinct(PageVisit.page_key))).scalar() or 0
    )
    return {
        "total_visits": total_visits,
        "unique_users": unique_users,
        "avg_visits_per_user": round(total_visits / unique_users, 2) if unique_users else 0,
        "avg_duration_seconds": round(float(avg_duration or 0), 1),
        "page_count": page_count,
    }


def _resolve_trend_granularity(
    start_at: Optional[datetime], end_at: Optional[datetime], requested: str
) -> str:
    granularity = (requested or "auto").lower()
    if granularity not in TREND_GRANULARITIES:
        raise HTTPException(status_code=400, detail="不支持的统计粒度")
    if not start_at or not end_at:
        return "day"
    span_days = (end_at.date() - start_at.date()).days + 1
    if granularity == "day":
        return "day"
    if granularity == "hour":
        return "hour"
    if granularity == "minute":
        return "minute" if span_days <= 1 else "hour"
    return "hour" if span_days <= 1 else "day"


def _trend_bucket_label(bucket: Optional[datetime], granularity: str) -> str:
    if not bucket:
        return ""
    if granularity == "minute":
        return bucket.strftime("%Y-%m-%d %H:%M")
    if granularity == "hour":
        return bucket.strftime("%Y-%m-%d %H:00")
    return bucket.strftime("%Y-%m-%d")


def _visit_dict(visit: PageVisit, now: datetime) -> dict:
    duration = visit.duration_seconds or 0
    is_open = visit.leave_at is None
    if is_open:
        duration = _calc_duration(visit.enter_at, visit.last_seen_at, now)
    return {
        "id": visit.id,
        "session_id": visit.session_id,
        "user_id": visit.user_id,
        "username": visit.username,
        "display_name": visit.display_name,
        "system_role": visit.system_role,
        "page_key": visit.page_key,
        "page_path": visit.page_path,
        "page_title": visit.page_title,
        "tab_key": visit.tab_key,
        "tab_title": visit.tab_title,
        "enter_at": _iso(visit.enter_at),
        "last_seen_at": _iso(visit.last_seen_at),
        "leave_at": _iso(visit.leave_at),
        "duration_seconds": duration,
        "is_open": is_open,
    }


def _click_dict(event: ClickEvent) -> dict:
    return {
        "id": event.id,
        "session_id": event.session_id,
        "visit_id": event.visit_id,
        "user_id": event.user_id,
        "username": event.username,
        "display_name": event.display_name,
        "system_role": event.system_role,
        "page_key": event.page_key,
        "page_path": event.page_path,
        "page_title": event.page_title,
        "tab_key": event.tab_key,
        "tab_title": event.tab_title,
        "event_key": event.event_key,
        "event_label": event.event_label,
        "event_context": event.event_context,
        "event_type": event.event_type,
        "event_time": _iso(event.event_time),
    }


@router.post("/enter")
def enter_page(
    body: VisitEnterRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    now = datetime.now()
    session_id = _clean_text(body.session_id)
    _close_stale_visits(db, now)
    previous = (
        db.query(PageVisit)
        .filter(
            PageVisit.user_id == current_user["id"],
            PageVisit.session_id == session_id,
            PageVisit.leave_at.is_(None),
        )
        .all()
    )
    for visit in previous:
        visit.leave_at = now
        visit.duration_seconds = _calc_duration(visit.enter_at, visit.last_seen_at, now)

    snapshot = _snapshot(current_user)
    visit = PageVisit(
        session_id=session_id,
        page_key=_clean_text(body.page_key),
        page_path=_clean_text(body.page_path),
        page_title=_clean_text(body.page_title),
        tab_key=_clean_text(body.tab_key),
        tab_title=_clean_text(body.tab_title),
        enter_at=now,
        last_seen_at=now,
        duration_seconds=0,
        **snapshot,
    )
    db.add(visit)
    db.commit()
    db.refresh(visit)
    return {"id": visit.id, "enter_at": _iso(visit.enter_at)}


@router.post("/{visit_id}/leave")
def leave_page(
    visit_id: int,
    body: Optional[VisitUpdateRequest] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    visit = (
        db.query(PageVisit)
        .filter(PageVisit.id == visit_id, PageVisit.user_id == current_user["id"])
        .first()
    )
    if not visit:
        raise HTTPException(status_code=404, detail="访问记录不存在")
    now = datetime.now()
    if body:
        if body.tab_key is not None:
            visit.tab_key = _clean_text(body.tab_key)
        if body.tab_title is not None:
            visit.tab_title = _clean_text(body.tab_title)
    if visit.leave_at is None:
        visit.leave_at = now
        visit.last_seen_at = now
        visit.duration_seconds = _calc_duration(visit.enter_at, visit.last_seen_at, now)
        db.commit()
    return {"id": visit.id, "duration_seconds": visit.duration_seconds or 0}


@router.post("/{visit_id}/heartbeat")
def heartbeat(
    visit_id: int,
    body: Optional[VisitUpdateRequest] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    visit = (
        db.query(PageVisit)
        .filter(PageVisit.id == visit_id, PageVisit.user_id == current_user["id"])
        .first()
    )
    if not visit:
        raise HTTPException(status_code=404, detail="访问记录不存在")
    now = datetime.now()
    if visit.leave_at is None:
        visit.last_seen_at = now
        if body:
            if body.tab_key is not None:
                visit.tab_key = _clean_text(body.tab_key)
            if body.tab_title is not None:
                visit.tab_title = _clean_text(body.tab_title)
        db.commit()
    return {"id": visit.id, "last_seen_at": _iso(visit.last_seen_at)}


@router.post("/{visit_id}/tab")
def update_tab(
    visit_id: int,
    body: VisitUpdateRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    visit = (
        db.query(PageVisit)
        .filter(PageVisit.id == visit_id, PageVisit.user_id == current_user["id"])
        .first()
    )
    if not visit:
        raise HTTPException(status_code=404, detail="访问记录不存在")
    if body.tab_key is not None:
        visit.tab_key = _clean_text(body.tab_key)
    if body.tab_title is not None:
        visit.tab_title = _clean_text(body.tab_title)
    visit.last_seen_at = datetime.now()
    db.commit()
    return {"id": visit.id, "tab_key": visit.tab_key, "tab_title": visit.tab_title}


@router.post("/clicks")
def report_clicks(
    body: ClickBatchRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    if len(body.events) > MAX_CLICK_BATCH:
        raise HTTPException(status_code=400, detail=f"单次最多上报 {MAX_CLICK_BATCH} 条点击")
    if not body.events:
        return {"inserted": 0}

    visit_ids = {e.visit_id for e in body.events if e.visit_id}
    valid_visit_ids = set()
    if visit_ids:
        valid_visit_ids = {
            row[0]
            for row in db.query(PageVisit.id)
            .filter(PageVisit.user_id == current_user["id"], PageVisit.id.in_(visit_ids))
            .all()
        }

    snapshot = _snapshot(current_user)
    now = datetime.now()
    rows = []
    for event in body.events:
        event_key = (_clean_text(event.event_key) or "")[:200]
        if not event_key:
            continue
        rows.append(
            ClickEvent(
                session_id=_clean_text(event.session_id),
                visit_id=event.visit_id if event.visit_id in valid_visit_ids else None,
                page_key=_clean_text(event.page_key),
                page_path=_clean_text(event.page_path),
                page_title=_clean_text(event.page_title),
                tab_key=_clean_text(event.tab_key),
                tab_title=_clean_text(event.tab_title),
                event_key=event_key,
                event_label=(_clean_text(event.event_label) or "")[:200] or None,
                event_context=_clean_json(event.event_context),
                event_type=_clean_text(event.event_type or "click"),
                event_time=now,
                **snapshot,
            )
        )
    if rows:
        db.add_all(rows)
        db.commit()
    return {"inserted": len(rows)}


@router.get("/hide-list")
def get_hide_list(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "system.config")
    config = _read_hide_list(db)
    role_rows = db.query(Role.id, Role.name).order_by(Role.name).all()
    user_rows = (
        db.query(User.id, User.username, User.display_name)
        .order_by(User.display_name, User.username)
        .all()
    )
    return {
        "role_ids": config["role_ids"],
        "user_ids": config["user_ids"],
        "roles": [{"id": row.id, "name": row.name} for row in role_rows],
        "users": [
            {
                "id": row.id,
                "username": row.username,
                "display_name": row.display_name,
            }
            for row in user_rows
        ],
    }


@router.put("/hide-list")
def put_hide_list(
    body: AccessStatsHideListRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    require_permission(current_user, "system.config")
    role_ids = sorted({int(item) for item in body.role_ids})
    user_ids = sorted({int(item) for item in body.user_ids})
    rec = db.query(AppConfig).filter(AppConfig.key == ACCESS_STATS_HIDE_LIST_KEY).first()
    if not rec:
        rec = AppConfig(key=ACCESS_STATS_HIDE_LIST_KEY, value="")
        db.add(rec)
    rec.value = json.dumps(
        {"role_ids": role_ids, "user_ids": user_ids}, ensure_ascii=False
    )
    db.commit()
    return {"role_ids": role_ids, "user_ids": user_ids}


@router.get("/active")
def get_active_visits(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access_view(current_user)
    now = datetime.now()
    cutoff = now - IDLE_TIMEOUT
    query = _apply_page_scope(
        _apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user
    )
    rows = (
        query.filter(PageVisit.leave_at.is_(None), PageVisit.last_seen_at >= cutoff)
        .order_by(PageVisit.last_seen_at.desc())
        .all()
    )
    items = [
        {
            "id": visit.id,
            "user_id": visit.user_id,
            "username": visit.username,
            "display_name": visit.display_name,
            "system_role": visit.system_role,
            "page_key": visit.page_key,
            "page_path": visit.page_path,
            "page_title": visit.page_title,
            "tab_key": visit.tab_key,
            "tab_title": visit.tab_title,
            "enter_at": _iso(visit.enter_at),
            "last_seen_at": _iso(visit.last_seen_at),
            "duration_seconds": _calc_duration(visit.enter_at, visit.last_seen_at, now),
            "idle_seconds": max(
                0, int((now - (visit.last_seen_at or now)).total_seconds())
            ),
        }
        for visit in rows
    ]
    return {"items": items, "total": len(items)}


@router.get("/activity")
def get_activity(
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    keyword: Optional[str] = None,
    dimension: str = Query("page"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access_view(current_user)
    if dimension not in ("page", "user"):
        raise HTTPException(status_code=400, detail="不支持的统计维度")

    now = datetime.now()
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)
    if not start_at and not end_at:
        today = now.date()
        start_at = datetime.combine(today, dt_time.min)
        end_at = datetime.combine(today, dt_time.max)
    elif start_at and not end_at:
        end_at = datetime.combine(start_at.date(), dt_time.max)
    elif end_at and not start_at:
        start_at = datetime.combine(end_at.date(), dt_time.min)
    if end_at < start_at:
        raise HTTPException(status_code=400, detail="时间范围不正确")
    span_days = (end_at.date() - start_at.date()).days + 1
    if span_days > 92:
        raise HTTPException(status_code=400, detail="时间范围最多 92 天")

    granularity = "hour" if span_days <= 1 else "day"
    bucket_expr = func.date_trunc(granularity, PageVisit.enter_at)

    base = _apply_page_scope(
        _apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user
    )
    base = _apply_visit_filters(
        base, start_at, end_at, user_id, system_role, page_key, tab_key, keyword
    )

    if dimension == "page":
        group_cols = [
            PageVisit.page_key,
            PageVisit.page_title,
            PageVisit.tab_key,
            PageVisit.tab_title,
        ]
    else:
        group_cols = [
            PageVisit.user_id,
            PageVisit.username,
            PageVisit.display_name,
        ]

    rows = (
        base.with_entities(
            bucket_expr.label("bucket"),
            *group_cols,
            func.count(PageVisit.id).label("visits"),
            func.count(func.distinct(PageVisit.user_id)).label("unique_users"),
            func.sum(_duration_expr(now)).label("duration_seconds"),
        )
        .group_by(bucket_expr, *group_cols)
        .order_by(bucket_expr)
        .limit(5000)
        .all()
    )

    items = []
    for row in rows:
        bucket = row.bucket
        if granularity == "hour":
            label = bucket.strftime("%Y-%m-%d %H:00") if bucket else ""
        else:
            label = bucket.strftime("%Y-%m-%d") if bucket else ""
        item = {
            "bucket": label,
            "visits": row.visits,
            "unique_users": row.unique_users,
            "duration_seconds": int(round(float(row.duration_seconds or 0))),
        }
        if dimension == "page":
            item.update(
                page_key=row.page_key,
                page_title=row.page_title,
                tab_key=row.tab_key,
                tab_title=row.tab_title,
            )
        else:
            item.update(
                user_id=row.user_id,
                username=row.username,
                display_name=row.display_name,
            )
        items.append(item)
    return {"granularity": granularity, "dimension": dimension, "rows": items}


@router.get("/person-activity")
def get_person_activity(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access(current_user, "view_records")
    now = datetime.now()
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)

    base = _apply_page_scope(
        _apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user
    )
    base = _apply_visit_filters(
        base, start_at, end_at, user_id, system_role, page_key, tab_key, keyword
    )

    day_col = func.date(PageVisit.enter_at)
    duration_expr = _duration_expr(now)
    group_cols = [
        day_col,
        PageVisit.user_id,
        PageVisit.username,
        PageVisit.display_name,
        PageVisit.system_role,
        PageVisit.page_key,
        PageVisit.page_title,
        PageVisit.tab_key,
        PageVisit.tab_title,
    ]
    grouped = base.with_entities(
        *group_cols,
        func.count(PageVisit.id).label("visits"),
        func.sum(duration_expr).label("total_duration"),
        func.avg(duration_expr).label("avg_duration"),
        func.min(PageVisit.enter_at).label("first_at"),
        func.max(func.coalesce(PageVisit.leave_at, PageVisit.last_seen_at)).label("last_at"),
    ).group_by(*group_cols)

    total = db.query(func.count()).select_from(grouped.subquery()).scalar() or 0
    rows = (
        grouped.order_by(day_col.desc(), func.count(PageVisit.id).desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    include_clicks = check_permission(current_user, "access_stats.view_clicks")
    click_map: dict = {}
    if include_clicks and rows:
        days = sorted({row[0] for row in rows if row[0]})
        users = {row.user_id for row in rows}
        pages = {row.page_key for row in rows if row.page_key}
        click_day = func.date(ClickEvent.event_time)
        cq = _apply_page_scope(
            _apply_scope(db.query(ClickEvent), ClickEvent, current_user, db), ClickEvent, current_user
        )
        cq = _apply_click_filters(
            cq, start_at, end_at, user_id, system_role, page_key, tab_key, None, keyword
        )
        click_rows = (
            cq.filter(click_day.in_(days), ClickEvent.user_id.in_(users), ClickEvent.page_key.in_(pages))
            .with_entities(
                click_day.label("day"),
                ClickEvent.user_id,
                ClickEvent.page_key,
                ClickEvent.event_label,
                ClickEvent.event_key,
                func.count(ClickEvent.id).label("clicks"),
            )
            .group_by(click_day, ClickEvent.user_id, ClickEvent.page_key, ClickEvent.event_label, ClickEvent.event_key)
            .all()
        )
        for click in click_rows:
            key = (str(click.day), click.user_id, click.page_key)
            click_map.setdefault(key, []).append(
                {"label": click.event_label or click.event_key, "count": click.clicks}
            )

    items = []
    for row in rows:
        item = {
            "day": str(row[0]),
            "user_id": row.user_id,
            "username": row.username,
            "display_name": row.display_name,
            "system_role": row.system_role,
            "page_key": row.page_key,
            "page_title": row.page_title,
            "tab_key": row.tab_key,
            "tab_title": row.tab_title,
            "visits": row.visits,
            "total_duration_seconds": int(round(float(row.total_duration or 0))),
            "avg_duration_seconds": int(round(float(row.avg_duration or 0))),
            "first_at": _iso(row.first_at),
            "last_at": _iso(row.last_at),
        }
        if include_clicks:
            events = sorted(
                click_map.get((str(row[0]), row.user_id, row.page_key), []),
                key=lambda e: -e["count"],
            )
            item["events"] = events
            item["click_count"] = sum(e["count"] for e in events)
        items.append(item)

    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/user-summary")
def get_user_summary(
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    keyword: Optional[str] = None,
    limit: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access(current_user, "view_records")
    now = datetime.now()
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)

    base = _apply_page_scope(
        _apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user
    )
    base = _apply_visit_filters(
        base, start_at, end_at, user_id, system_role, page_key, tab_key, keyword
    )

    duration_expr = _duration_expr(now)
    user_cols = [
        PageVisit.user_id,
        PageVisit.username,
        PageVisit.display_name,
        PageVisit.system_role,
    ]
    rows = (
        base.with_entities(
            *user_cols,
            func.count(PageVisit.id).label("visits"),
            func.sum(duration_expr).label("total_duration"),
            func.max(func.coalesce(PageVisit.leave_at, PageVisit.last_seen_at)).label("last_at"),
        )
        .group_by(*user_cols)
        .order_by(func.count(PageVisit.id).desc())
        .limit(limit)
        .all()
    )

    user_ids = [row.user_id for row in rows]
    top_pages: dict = {}
    if user_ids:
        page_cols = [
            PageVisit.user_id,
            PageVisit.page_key,
            PageVisit.page_title,
            PageVisit.tab_key,
            PageVisit.tab_title,
        ]
        page_rows = (
            base.filter(PageVisit.user_id.in_(user_ids))
            .with_entities(*page_cols, func.count(PageVisit.id).label("visits"))
            .group_by(*page_cols)
            .order_by(PageVisit.user_id, func.count(PageVisit.id).desc())
            .all()
        )
        for row in page_rows:
            top_pages.setdefault(
                row.user_id,
                {
                    "page_key": row.page_key,
                    "page_title": row.page_title,
                    "tab_key": row.tab_key,
                    "tab_title": row.tab_title,
                    "visits": row.visits,
                },
            )

    items = []
    for row in rows:
        items.append(
            {
                "user_id": row.user_id,
                "username": row.username,
                "display_name": row.display_name,
                "system_role": row.system_role,
                "visits": row.visits,
                "total_duration_seconds": int(round(float(row.total_duration or 0))),
                "last_at": _iso(row.last_at),
                "top_page": top_pages.get(row.user_id),
            }
        )
    return {"items": items, "total": len(items)}


@router.get("/records")
def get_records(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access(current_user, "view_records")
    now = datetime.now()
    _close_stale_visits(db, now)
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)

    query = _apply_page_scope(_apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user)
    query = _apply_visit_filters(
        query, start_at, end_at, user_id, system_role, page_key, tab_key, keyword
    )
    total = query.count()
    items = (
        query.order_by(PageVisit.enter_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"items": [_visit_dict(item, now) for item in items], "total": total}


@router.get("/stats")
def get_stats(
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    keyword: Optional[str] = None,
    compare: bool = True,
    trend_granularity: str = "auto",
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access_view(current_user)
    _close_stale_visits(db)
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)

    base = _apply_page_scope(_apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user)
    base = _apply_visit_filters(
        base, start_at, end_at, user_id, system_role, page_key, tab_key, keyword
    )

    totals = _visit_totals(base)
    total_visits = totals["total_visits"]
    unique_users = totals["unique_users"]
    avg_duration = totals["avg_duration_seconds"]
    page_count = totals["page_count"]

    previous = None
    if compare and start_at and end_at and end_at >= start_at:
        span = end_at - start_at
        prev_end = start_at - timedelta(microseconds=1)
        prev_start = prev_end - span
        prev_base = _apply_page_scope(
            _apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user
        )
        prev_base = _apply_visit_filters(
            prev_base, prev_start, prev_end, user_id, system_role, page_key, tab_key, keyword
        )
        previous = _visit_totals(prev_base)

    granularity = _resolve_trend_granularity(start_at, end_at, trend_granularity)
    trend_bucket = func.date_trunc(granularity, PageVisit.enter_at)
    trend_rows = (
        base.with_entities(
            trend_bucket.label("bucket"),
            func.count(PageVisit.id).label("visits"),
            func.count(func.distinct(PageVisit.user_id)).label("unique_users"),
            func.sum(_duration_expr()).label("duration_seconds"),
            func.count(func.distinct(PageVisit.page_key)).label("page_count"),
        )
        .group_by(trend_bucket)
        .order_by(trend_bucket)
        .limit(MAX_TREND_BUCKETS)
        .all()
    )
    trend = [
        {
            "bucket": _trend_bucket_label(row.bucket, granularity),
            "visits": row.visits,
            "unique_users": row.unique_users,
            "duration_seconds": int(round(float(row.duration_seconds or 0))),
            "page_count": row.page_count,
        }
        for row in trend_rows
    ]

    top_pages = (
        base.with_entities(
            PageVisit.page_key,
            PageVisit.page_title,
            PageVisit.tab_key,
            PageVisit.tab_title,
            func.count(PageVisit.id).label("visits"),
            func.count(func.distinct(PageVisit.user_id)).label("unique_users"),
            func.avg(PageVisit.duration_seconds).label("avg_duration"),
        )
        .group_by(
            PageVisit.page_key,
            PageVisit.page_title,
            PageVisit.tab_key,
            PageVisit.tab_title,
        )
        .order_by(func.count(PageVisit.id).desc())
        .limit(10)
        .all()
    )

    top_users = (
        base.with_entities(
            PageVisit.user_id,
            PageVisit.username,
            PageVisit.display_name,
            PageVisit.system_role,
            func.count(PageVisit.id).label("visits"),
            func.avg(PageVisit.duration_seconds).label("avg_duration"),
        )
        .group_by(
            PageVisit.user_id,
            PageVisit.username,
            PageVisit.display_name,
            PageVisit.system_role,
        )
        .order_by(func.count(PageVisit.id).desc())
        .limit(10)
        .all()
    )

    top_duration_users = (
        base.with_entities(
            PageVisit.user_id,
            PageVisit.username,
            PageVisit.display_name,
            PageVisit.system_role,
            func.avg(PageVisit.duration_seconds).label("avg_duration"),
            func.count(PageVisit.id).label("visits"),
        )
        .filter(PageVisit.duration_seconds > 0)
        .group_by(
            PageVisit.user_id,
            PageVisit.username,
            PageVisit.display_name,
            PageVisit.system_role,
        )
        .order_by(func.avg(PageVisit.duration_seconds).desc())
        .limit(10)
        .all()
    )

    tab_distribution = (
        base.with_entities(
            PageVisit.tab_key,
            PageVisit.tab_title,
            func.count(PageVisit.id).label("visits"),
            func.count(func.distinct(PageVisit.user_id)).label("unique_users"),
            func.avg(func.nullif(PageVisit.duration_seconds, 0)).label("avg_duration"),
        )
        .group_by(PageVisit.tab_key, PageVisit.tab_title)
        .order_by(func.count(PageVisit.id).desc())
        .limit(10)
        .all()
    )

    role_distribution = (
        base.with_entities(
            PageVisit.system_role,
            func.count(PageVisit.id).label("visits"),
            func.count(func.distinct(PageVisit.user_id)).label("unique_users"),
        )
        .group_by(PageVisit.system_role)
        .order_by(func.count(PageVisit.id).desc())
        .all()
    )

    day_col = func.date(PageVisit.enter_at).label("day")
    daily_rows = (
        base.with_entities(
            day_col,
            func.count(PageVisit.id).label("visits"),
            func.count(func.distinct(PageVisit.user_id)).label("unique_users"),
        )
        .group_by(day_col)
        .order_by(day_col)
        .all()
    )
    daily_map = {
        str(row.day): {
            "date": str(row.day),
            "visits": row.visits,
            "unique_users": row.unique_users,
        }
        for row in daily_rows
    }
    if start_at and end_at:
        _fill_daily(daily_map, start_at.date(), end_at.date(), "visits", "unique_users")

    return {
        "total_visits": total_visits,
        "unique_users": unique_users,
        "avg_visits_per_user": round(total_visits / unique_users, 2) if unique_users else 0,
        "avg_duration_seconds": round(float(avg_duration or 0), 1),
        "page_count": page_count,
        "previous": previous,
        "trend_granularity": granularity,
        "trend": trend,
        "top_pages": [
            {
                "page_key": row.page_key,
                "page_title": row.page_title,
                "tab_key": row.tab_key,
                "tab_title": row.tab_title,
                "visits": row.visits,
                "unique_users": row.unique_users,
                "avg_duration_seconds": round(float(row.avg_duration or 0), 1),
            }
            for row in top_pages
        ],
        "top_users": [
            {
                "user_id": row.user_id,
                "username": row.username,
                "display_name": row.display_name,
                "system_role": row.system_role,
                "visits": row.visits,
                "avg_duration_seconds": round(float(row.avg_duration or 0), 1),
            }
            for row in top_users
        ],
        "top_duration_users": [
            {
                "user_id": row.user_id,
                "username": row.username,
                "display_name": row.display_name,
                "system_role": row.system_role,
                "avg_duration_seconds": round(float(row.avg_duration or 0), 1),
                "visits": row.visits,
            }
            for row in top_duration_users
        ],
        "tab_distribution": [
            {
                "tab_key": row.tab_key,
                "tab_title": row.tab_title,
                "visits": row.visits,
                "unique_users": row.unique_users,
                "avg_duration_seconds": round(float(row.avg_duration or 0), 1),
            }
            for row in tab_distribution
        ],
        "role_distribution": [
            {
                "system_role": row.system_role,
                "visits": row.visits,
                "unique_users": row.unique_users,
            }
            for row in role_distribution
        ],
        "daily_trend": [daily_map[key] for key in sorted(daily_map.keys())],
    }


def _fill_daily(daily_map: dict, start: date, end: date, visits_key: str, users_key: str) -> None:
    if end < start:
        return
    span = (end - start).days
    if span > 92:
        return
    current = start
    while current <= end:
        key = current.isoformat()
        if key not in daily_map:
            daily_map[key] = {"date": key, visits_key: 0, users_key: 0}
        current += timedelta(days=1)


@router.get("/clicks/stats")
def get_click_stats(
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    event_key: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access(current_user, "view_clicks")
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)

    base = _apply_page_scope(_apply_scope(db.query(ClickEvent), ClickEvent, current_user, db), ClickEvent, current_user)
    base = _apply_click_filters(
        base, start_at, end_at, user_id, system_role, page_key, tab_key, event_key, keyword
    )

    total_clicks = base.count()
    unique_users = (
        base.with_entities(func.count(func.distinct(ClickEvent.user_id))).scalar() or 0
    )

    top_events = (
        base.with_entities(
            ClickEvent.event_key,
            ClickEvent.event_label,
            ClickEvent.page_key,
            ClickEvent.page_title,
            ClickEvent.tab_key,
            ClickEvent.tab_title,
            func.count(ClickEvent.id).label("clicks"),
            func.count(func.distinct(ClickEvent.user_id)).label("unique_users"),
        )
        .group_by(
            ClickEvent.event_key,
            ClickEvent.event_label,
            ClickEvent.page_key,
            ClickEvent.page_title,
            ClickEvent.tab_key,
            ClickEvent.tab_title,
        )
        .order_by(func.count(ClickEvent.id).desc())
        .limit(10)
        .all()
    )

    top_users = (
        base.with_entities(
            ClickEvent.user_id,
            ClickEvent.username,
            ClickEvent.display_name,
            ClickEvent.system_role,
            func.count(ClickEvent.id).label("clicks"),
        )
        .group_by(
            ClickEvent.user_id,
            ClickEvent.username,
            ClickEvent.display_name,
            ClickEvent.system_role,
        )
        .order_by(func.count(ClickEvent.id).desc())
        .limit(10)
        .all()
    )

    top_charts = (
        base.with_entities(
            ClickEvent.event_key,
            ClickEvent.event_label,
            ClickEvent.page_key,
            ClickEvent.page_title,
            ClickEvent.tab_key,
            ClickEvent.tab_title,
            func.count(ClickEvent.id).label("clicks"),
            func.count(func.distinct(ClickEvent.user_id)).label("unique_users"),
        )
        .filter(ClickEvent.event_key.like("chart:%"))
        .group_by(
            ClickEvent.event_key,
            ClickEvent.event_label,
            ClickEvent.page_key,
            ClickEvent.page_title,
            ClickEvent.tab_key,
            ClickEvent.tab_title,
        )
        .order_by(func.count(ClickEvent.id).desc())
        .limit(10)
        .all()
    )

    role_distribution = (
        base.with_entities(
            ClickEvent.system_role,
            func.count(ClickEvent.id).label("clicks"),
            func.count(func.distinct(ClickEvent.user_id)).label("unique_users"),
        )
        .group_by(ClickEvent.system_role)
        .order_by(func.count(ClickEvent.id).desc())
        .all()
    )

    day_col = func.date(ClickEvent.event_time).label("day")
    daily_rows = (
        base.with_entities(
            day_col,
            func.count(ClickEvent.id).label("clicks"),
            func.count(func.distinct(ClickEvent.user_id)).label("unique_users"),
        )
        .group_by(day_col)
        .order_by(day_col)
        .all()
    )
    daily_map = {
        str(row.day): {
            "date": str(row.day),
            "clicks": row.clicks,
            "unique_users": row.unique_users,
        }
        for row in daily_rows
    }
    if start_at and end_at:
        _fill_daily(daily_map, start_at.date(), end_at.date(), "clicks", "unique_users")

    return {
        "total_clicks": total_clicks,
        "unique_users": unique_users,
        "avg_clicks_per_user": round(total_clicks / unique_users, 2) if unique_users else 0,
        "top_events": [
            {
                "event_key": row.event_key,
                "event_label": row.event_label,
                "page_key": row.page_key,
                "page_title": row.page_title,
                "tab_key": row.tab_key,
                "tab_title": row.tab_title,
                "clicks": row.clicks,
                "unique_users": row.unique_users,
            }
            for row in top_events
        ],
        "top_users": [
            {
                "user_id": row.user_id,
                "username": row.username,
                "display_name": row.display_name,
                "system_role": row.system_role,
                "clicks": row.clicks,
            }
            for row in top_users
        ],
        "top_charts": [
            {
                "event_key": row.event_key,
                "event_label": row.event_label,
                "page_key": row.page_key,
                "page_title": row.page_title,
                "tab_key": row.tab_key,
                "tab_title": row.tab_title,
                "clicks": row.clicks,
                "unique_users": row.unique_users,
            }
            for row in top_charts
        ],
        "role_distribution": [
            {
                "system_role": row.system_role,
                "clicks": row.clicks,
                "unique_users": row.unique_users,
            }
            for row in role_distribution
        ],
        "daily_trend": [daily_map[key] for key in sorted(daily_map.keys())],
    }


@router.get("/clicks")
def get_clicks(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    group_by: str = Query("user_event"),
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    event_key: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access(current_user, "view_clicks")
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)

    base = _apply_page_scope(_apply_scope(db.query(ClickEvent), ClickEvent, current_user, db), ClickEvent, current_user)
    base = _apply_click_filters(
        base, start_at, end_at, user_id, system_role, page_key, tab_key, event_key, keyword
    )

    if group_by == "detail":
        total = base.count()
        rows = (
            base.order_by(ClickEvent.event_time.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {"items": [_click_dict(row) for row in rows], "total": total, "group_by": group_by}

    if group_by == "event":
        group_cols = [
            ClickEvent.event_key,
            ClickEvent.event_label,
            ClickEvent.page_key,
            ClickEvent.page_title,
            ClickEvent.tab_key,
            ClickEvent.tab_title,
        ]
    elif group_by == "user_event":
        group_cols = [
            ClickEvent.user_id,
            ClickEvent.username,
            ClickEvent.display_name,
            ClickEvent.system_role,
            ClickEvent.page_key,
            ClickEvent.page_title,
            ClickEvent.tab_key,
            ClickEvent.tab_title,
            ClickEvent.event_key,
            ClickEvent.event_label,
        ]
    else:
        raise HTTPException(status_code=400, detail="不支持的 click group_by")

    grouped = base.with_entities(
        *group_cols,
        func.count(ClickEvent.id).label("click_count"),
        func.count(func.distinct(ClickEvent.user_id)).label("unique_users"),
        func.min(ClickEvent.event_time).label("first_at"),
        func.max(ClickEvent.event_time).label("last_at"),
    ).group_by(*group_cols)

    total = db.query(func.count()).select_from(grouped.subquery()).scalar() or 0
    rows = (
        grouped.order_by(func.count(ClickEvent.id).desc(), func.max(ClickEvent.event_time).desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = []
    for row in rows:
        item = {
            "click_count": row.click_count,
            "unique_users": row.unique_users,
            "first_at": _iso(row.first_at),
            "last_at": _iso(row.last_at),
            "page_key": row.page_key,
            "page_title": row.page_title,
            "tab_key": row.tab_key,
            "tab_title": row.tab_title,
            "event_key": row.event_key,
            "event_label": row.event_label,
        }
        if group_by == "user_event":
            item.update(
                {
                    "user_id": row.user_id,
                    "username": row.username,
                    "display_name": row.display_name,
                    "system_role": row.system_role,
                }
            )
        items.append(item)
    return {"items": items, "total": total, "group_by": group_by}


@router.get("/pages")
def get_pages(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access_view(current_user)
    query = _apply_page_scope(_apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user)
    rows = (
        query.with_entities(
            PageVisit.page_key,
            PageVisit.page_title,
            PageVisit.tab_key,
            PageVisit.tab_title,
        )
        .distinct()
        .order_by(PageVisit.page_title, PageVisit.tab_title)
        .all()
    )
    return [
        {
            "page_key": row.page_key,
            "page_title": row.page_title,
            "tab_key": row.tab_key,
            "tab_title": row.tab_title,
        }
        for row in rows
    ]


@router.get("/users")
def get_visible_users(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access_view(current_user)
    if not _can_view_all(current_user):
        return [
            {
                "id": current_user["id"],
                "username": current_user.get("username"),
                "display_name": current_user.get("display_name"),
                "system_role": current_user.get("role"),
            }
        ]
    rows = (
        db.query(User.id, User.username, User.display_name, User.role, Role.name)
        .outerjoin(Role, User.role_id == Role.id)
        .order_by(User.display_name, User.username)
        .all()
    )
    if not _is_admin_user(current_user):
        hidden = _hidden_user_ids(db)
        rows = [
            row for row in rows
            if row.id == current_user["id"] or row.id not in hidden
        ]
    return [
        {
            "id": row.id,
            "username": row.username,
            "display_name": row.display_name,
            "system_role": row[4] or row.role,
        }
        for row in rows
    ]


def _csv_response(header: list, rows: list, filename: str) -> StreamingResponse:
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/export")
def export_visits(
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access(current_user, "view_records")
    require_permission(current_user, "access_stats.export")
    now = datetime.now()
    _close_stale_visits(db, now)
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)

    query = _apply_page_scope(_apply_scope(db.query(PageVisit), PageVisit, current_user, db), PageVisit, current_user)
    query = _apply_visit_filters(
        query, start_at, end_at, user_id, system_role, page_key, tab_key, keyword
    )
    items = query.order_by(PageVisit.enter_at.desc()).limit(MAX_EXPORT_ROWS).all()
    rows = []
    for item in items:
        data = _visit_dict(item, now)
        rows.append(
            [
                data["display_name"] or data["username"],
                data["username"],
                data["page_title"] or data["page_key"],
                data["tab_title"] or data["tab_key"] or "",
                data["enter_at"] or "",
                data["leave_at"] or "",
                data["duration_seconds"],
            ]
        )
    return _csv_response(
        ["访问人", "用户名", "页面", "Tab", "进入时间", "离开时间", "停留秒数"],
        rows,
        "access_visits.csv",
    )


@router.get("/clicks/export")
def export_clicks(
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    user_id: Optional[int] = None,
    system_role: Optional[str] = None,
    page_key: Optional[str] = None,
    tab_key: Optional[str] = None,
    event_key: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _require_access(current_user, "view_clicks")
    require_permission(current_user, "access_stats.export")
    start_at = _parse_dt(start_time)
    end_at = _parse_dt(end_time, end_of_day=True)

    query = _apply_page_scope(_apply_scope(db.query(ClickEvent), ClickEvent, current_user, db), ClickEvent, current_user)
    query = _apply_click_filters(
        query, start_at, end_at, user_id, system_role, page_key, tab_key, event_key, keyword
    )
    items = query.order_by(ClickEvent.event_time.desc()).limit(MAX_EXPORT_ROWS).all()
    rows = []
    for item in items:
        rows.append(
            [
                item.display_name or item.username,
                item.username,
                item.page_title or item.page_key or "",
                item.tab_title or item.tab_key or "",
                item.event_label or item.event_key,
                item.event_key,
                _context_text(item.event_context),
                _iso(item.event_time) or "",
            ]
        )
    return _csv_response(
        ["访问人", "用户名", "页面", "Tab", "点击功能", "事件标识", "上下文", "点击时间"],
        rows,
        "access_clicks.csv",
    )


def _context_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        import json

        return json.dumps(value, ensure_ascii=False)
    except Exception:
        return str(value)
