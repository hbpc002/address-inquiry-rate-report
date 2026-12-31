"""合约到期提醒：规则选择、模板渲染、企微推送与定时执行。"""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.crypto import decrypt_secret, encrypt_secret
from app.models.contract_reminder import (
    ContractReminderDelivery,
    ContractReminderRun,
    ContractReminderSetting,
    ContractRosterEntry,
)

DEFAULT_ADVANCE_DAYS = [60]
DEFAULT_TITLE = "【合约到期提醒】"
DEFAULT_CONTENT = (
    "{岗位及岗级} {姓名} 合约将于 {合同终止时间} 到期（{到期状态}），"
    "请群里的班长及时联系员工续签合同。"
)
ALLOWED_VARIABLES = [
    "岗位及岗级", "姓名", "所属部门", "地市", "区县",
    "合同终止时间", "剩余天数", "到期状态",
]
PROCESS_LOCK = threading.Lock()
ADVISORY_LOCK_KEY = 1836274100


def get_local_now(now: datetime | None = None, tz_name: str = "Asia/Shanghai") -> datetime:
    tz = ZoneInfo(tz_name or "Asia/Shanghai")
    if now is None:
        return datetime.now(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=tz)
    return now.astimezone(tz)


def get_today(now: datetime | None = None, tz_name: str = "Asia/Shanghai") -> date:
    return get_local_now(now, tz_name).date()


def get_settings_row(db) -> ContractReminderSetting:
    row = db.query(ContractReminderSetting).filter(ContractReminderSetting.id == 1).first()
    if not row:
        row = ContractReminderSetting(
            id=1,
            enabled=False,
            advance_days=list(DEFAULT_ADVANCE_DAYS),
            send_time="09:00",
            timezone="Asia/Shanghai",
            message_type="text",
            title=DEFAULT_TITLE,
            content_template=DEFAULT_CONTENT,
        )
        db.add(row)
        try:
            db.commit()
            db.refresh(row)
        except IntegrityError:
            # API 与后台 worker 可能同时首次初始化配置，唯一主键冲突时复用已有行。
            db.rollback()
            row = db.query(ContractReminderSetting).filter(ContractReminderSetting.id == 1).first()
            if not row:
                raise
    return row


def normalize_advance_days(days: Any) -> list[int]:
    if not isinstance(days, (list, tuple)):
        raise ValueError("提前提醒档位必须是天数列表")
    cleaned = sorted({int(item) for item in days})
    if not cleaned:
        raise ValueError("至少设置一个提前提醒档位")
    if any(day < 0 or day > 3650 for day in cleaned):
        raise ValueError("提前提醒档位应在 0 到 3650 天之间")
    return cleaned


def validate_send_time(value: str) -> str:
    text_value = str(value or "").strip()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", text_value):
        raise ValueError("推送时间格式应为 HH:MM")
    return text_value


def validate_content_template(value: str) -> str:
    text_value = str(value or "").strip()
    if not text_value:
        raise ValueError("提醒内容不能为空")
    if len(text_value) > 1000:
        raise ValueError("提醒内容不能超过 1000 个字符")
    used = re.findall(r"\{([^{}]+)\}", text_value)
    invalid = [name for name in used if name not in ALLOWED_VARIABLES]
    if invalid:
        raise ValueError("提醒内容包含不支持的变量：" + "、".join(sorted(set(invalid))))
    return text_value


def validate_webhook_url(value: str) -> str:
    url = str(value or "").strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() != "qyapi.weixin.qq.com":
        raise ValueError("Webhook 必须是企业微信官方地址 https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...")
    if parsed.path.rstrip("/") != "/cgi-bin/webhook/send":
        raise ValueError("Webhook 路径不正确，应为 /cgi-bin/webhook/send")
    query = urllib.parse.parse_qs(parsed.query)
    if not (query.get("key") or [""])[0].strip():
        raise ValueError("Webhook 缺少 key 参数")
    return url


def mask_webhook_url(url: str) -> str:
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    key = (query.get("key") or [""])[0]
    if len(key) <= 8:
        masked_key = "****"
    else:
        masked_key = f"{key[:4]}****{key[-4:]}"
    return urllib.parse.urlunparse(parsed._replace(query=f"key={masked_key}"))


def set_webhook(setting: ContractReminderSetting, url: str | None) -> None:
    if url is None:
        return
    url = str(url).strip()
    if not url:
        setting.webhook_url_encrypted = None
        setting.webhook_url_masked = None
        return
    validate_webhook_url(url)
    setting.webhook_url_encrypted = encrypt_secret(url)
    setting.webhook_url_masked = mask_webhook_url(url)


def get_webhook(setting: ContractReminderSetting) -> str | None:
    if not setting.webhook_url_encrypted:
        return None
    return decrypt_secret(setting.webhook_url_encrypted)


def serialize_settings(setting: ContractReminderSetting) -> dict[str, Any]:
    return {
        "enabled": bool(setting.enabled),
        "advance_days": list(setting.advance_days or DEFAULT_ADVANCE_DAYS),
        "send_time": setting.send_time or "09:00",
        "timezone": setting.timezone or "Asia/Shanghai",
        "has_webhook": bool(setting.webhook_url_encrypted),
        "webhook_masked": setting.webhook_url_masked or "",
        "message_type": setting.message_type or "text",
        "title": setting.title or DEFAULT_TITLE,
        "content_template": setting.content_template or DEFAULT_CONTENT,
        "allowed_variables": ALLOWED_VARIABLES,
        "last_run_at": setting.last_run_at.isoformat() if setting.last_run_at else None,
        "last_run_status": setting.last_run_status,
        "last_run_message": setting.last_run_message,
    }


def select_trigger(contract_end_date: date | None, thresholds: list[int], today: date):
    """选择本次应触发的提醒档位。

    - 到期前：只取已进入的、最接近到期的档位（min(thresholds where days <= t)），每个档位只发一次。
    - 到期后：每天生成一个 expired 触发，合同终止时间未更新则次日再次提醒。
    """
    if not contract_end_date:
        return None
    days = (contract_end_date - today).days
    if days < 0:
        return {
            "trigger_type": "expired",
            "threshold_days": None,
            "days_remaining": days,
            "dedupe_suffix": f"expired:{today.isoformat()}",
        }
    applicable = [int(day) for day in thresholds if days <= int(day)]
    if not applicable:
        return None
    threshold = min(applicable)
    return {
        "trigger_type": "threshold",
        "threshold_days": threshold,
        "days_remaining": days,
        "dedupe_suffix": f"threshold:{threshold}",
    }


def build_dedupe_key(subject_key: str, contract_end_date: date, suffix: str) -> str:
    return f"{subject_key}|{contract_end_date.isoformat()}|{suffix}"


def latest_delivery_for_key(db, dedupe_key: str) -> ContractReminderDelivery | None:
    return db.query(ContractReminderDelivery).filter(
        ContractReminderDelivery.dedupe_key == dedupe_key
    ).order_by(ContractReminderDelivery.id.desc()).first()


def latest_deliveries_by_keys(db, keys: list[str]) -> dict[str, ContractReminderDelivery]:
    if not keys:
        return {}
    rows = db.query(ContractReminderDelivery).filter(
        ContractReminderDelivery.dedupe_key.in_(keys)
    ).order_by(ContractReminderDelivery.id.desc()).all()
    result: dict[str, ContractReminderDelivery] = {}
    for row in rows:
        result.setdefault(row.dedupe_key, row)
    return result


def format_local_datetime(value: datetime | None, tz_name: str = "Asia/Shanghai") -> str | None:
    if not value:
        return None
    tz = ZoneInfo(tz_name or "Asia/Shanghai")
    local_value = value.replace(tzinfo=timezone.utc).astimezone(tz)
    return local_value.strftime("%Y-%m-%d %H:%M:%S")


def _sanitize_value(value: Any) -> str:
    return re.sub(r"[\r\n]+", " ", str(value if value is not None else "")).strip()


def entry_template_values(entry: ContractRosterEntry, today: date) -> dict[str, str]:
    data = entry.data or {}
    end_date = entry.contract_end_date
    days = (end_date - today).days if end_date else 0
    if days < 0:
        status = f"已到期{abs(days)}天"
    elif days == 0:
        status = "今天到期"
    else:
        status = f"剩余{days}天"
    contract_end_display = entry.contract_end_raw or (end_date.isoformat() if end_date else "")
    return {
        "岗位及岗级": _sanitize_value(data.get("position_level") or entry.position_level),
        "姓名": _sanitize_value(data.get("name") or entry.name),
        "所属部门": _sanitize_value(data.get("department") or entry.department),
        "地市": _sanitize_value(data.get("city") or entry.city),
        "区县": _sanitize_value(data.get("district") or entry.district),
        "合同终止时间": _sanitize_value(contract_end_display),
        "剩余天数": str(days),
        "到期状态": status,
    }


def render_template(template: str, values: dict[str, str]) -> str:
    def repl(match):
        return values.get(match.group(1), match.group(0))
    return re.sub(r"\{([^{}]+)\}", repl, template or DEFAULT_CONTENT).strip()


def render_entry_content(setting: ContractReminderSetting, entry: ContractRosterEntry, today: date) -> str:
    return render_template(setting.content_template or DEFAULT_CONTENT, entry_template_values(entry, today))


def build_test_message(setting: ContractReminderSetting, today: date | None = None) -> str:
    today = today or get_today()
    values = {
        "岗位及岗级": "客服代表",
        "姓名": "测试员工",
        "所属部门": "客服部",
        "地市": "南宁市",
        "区县": "青秀区",
        "合同终止时间": (today + timedelta(days=30)).isoformat(),
        "剩余天数": "30",
        "到期状态": "剩余30天",
    }
    line = render_template(setting.content_template or DEFAULT_CONTENT, values)
    title = (setting.title or DEFAULT_TITLE).strip()
    return f"{title}\n{line}\n\n（测试消息，未使用真实员工数据）" if title else f"{line}\n\n（测试消息，未使用真实员工数据）"


def _max_message_bytes(message_type: str) -> int:
    return 3800 if message_type == "markdown" else 1800


def compose_messages(setting: ContractReminderSetting, entries: list[ContractRosterEntry], today: date) -> list[tuple[str, list[tuple[ContractRosterEntry, str]]]]:
    title = (setting.title or "").strip()
    max_bytes = _max_message_bytes(setting.message_type)
    chunks: list[tuple[str, list[tuple[ContractRosterEntry, str]]]] = []
    current: list[tuple[ContractRosterEntry, str]] = []
    current_lines: list[str] = []
    current_size = len((title + "\n").encode("utf-8")) if title else 0

    def flush():
        nonlocal current, current_lines, current_size
        if not current:
            return
        parts = ([title] if title else []) + current_lines
        chunks.append(("\n".join(parts), current))
        current = []
        current_lines = []
        current_size = len((title + "\n").encode("utf-8")) if title else 0

    for entry in entries:
        line = render_entry_content(setting, entry, today)
        line_bytes = len((line + "\n").encode("utf-8"))
        if current and current_size + line_bytes > max_bytes:
            flush()
        current.append((entry, line))
        current_lines.append(line)
        current_size += line_bytes
    flush()
    return chunks


def _post_wecom(url: str, payload: dict[str, Any], timeout: int = 15) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
        raise RuntimeError(f"企微接口 HTTP {exc.code}: {detail[:300]}") from exc
    except Exception as exc:
        raise RuntimeError(f"企微接口请求失败: {exc}") from exc
    try:
        result = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"企微接口返回非 JSON: {body[:300]}") from exc
    if int(result.get("errcode", -1)) != 0:
        raise RuntimeError(f"企微接口返回错误 {result.get('errcode')}: {result.get('errmsg', '')}")
    return result


def send_wecom_message(url: str, content: str, message_type: str = "text") -> dict[str, Any]:
    validate_webhook_url(url)
    if message_type == "markdown":
        payload = {"msgtype": "markdown", "markdown": {"content": content}}
    else:
        payload = {"msgtype": "text", "text": {"content": content}}
    return _post_wecom(url, payload)


def send_test_message(setting: ContractReminderSetting, today: date | None = None) -> str:
    url = get_webhook(setting)
    if not url:
        raise ValueError("请先保存 Webhook 地址")
    content = build_test_message(setting, today)
    send_wecom_message(url, content, setting.message_type)
    return content


@contextmanager
def reminder_run_lock(db):
    dialect = getattr(db.bind, "dialect", None)
    acquired = True
    is_postgres = getattr(dialect, "name", "") == "postgresql"
    lock_conn = None
    if is_postgres:
        # 会话级 advisory lock 必须由同一数据库连接持有和释放；
        # 不能复用 db 的连接，因为业务提交后连接会回到连接池，解锁可能落到其他连接上。
        lock_conn = db.get_bind().connect()
        acquired = bool(lock_conn.execute(
            text("SELECT pg_try_advisory_lock(:key)"), {"key": ADVISORY_LOCK_KEY}
        ).scalar())
        lock_conn.commit()
    else:
        acquired = PROCESS_LOCK.acquire(blocking=False)
    try:
        yield acquired
    finally:
        if acquired:
            if is_postgres:
                try:
                    lock_conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": ADVISORY_LOCK_KEY})
                    lock_conn.commit()
                except Exception:
                    lock_conn.rollback()
                finally:
                    lock_conn.close()
            else:
                PROCESS_LOCK.release()
        elif lock_conn is not None:
            lock_conn.close()


def cancel_reminder_mark(db, entry: ContractRosterEntry, today: date, user_id: int | None) -> dict[str, Any]:
    setting = get_settings_row(db)
    thresholds = list(setting.advance_days or DEFAULT_ADVANCE_DAYS)
    selected = select_trigger(entry.contract_end_date, thresholds, today)
    if not selected:
        raise ValueError("当前合同不在提醒范围内，无需取消标记")
    dedupe_key = build_dedupe_key(entry.subject_key, entry.contract_end_date, selected["dedupe_suffix"])
    with reminder_run_lock(db) as acquired:
        if not acquired:
            raise RuntimeError("提醒任务正在执行，请稍后重试")
        delivery = db.query(ContractReminderDelivery).filter(
            ContractReminderDelivery.dedupe_key == dedupe_key,
            ContractReminderDelivery.status == "sent",
            ContractReminderDelivery.cancelled_at.is_(None),
        ).order_by(ContractReminderDelivery.id.desc()).first()
        if not delivery:
            raise ValueError("当前档位没有可取消的已推送标记")
        delivery.cancelled_at = datetime.utcnow()
        delivery.cancelled_by = user_id
        db.commit()
        return {
            "delivery_id": delivery.id,
            "trigger_type": selected["trigger_type"],
            "threshold_days": selected["threshold_days"],
            "contract_end_date": entry.contract_end_date.isoformat(),
        }


def _finish_setting(setting: ContractReminderSetting, run: ContractReminderRun) -> None:
    setting.last_run_at = datetime.utcnow()
    setting.last_run_status = run.status
    setting.last_run_message = (run.message or "")[:1000]


def run_due_reminders(
    db,
    trigger: str = "schedule",
    user_id: int | None = None,
    now: datetime | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """执行一次到期检查并推送。

    force=True 用于测试/手工入口，可忽略 enabled=False，但仍需要 Webhook。
    """
    setting = get_settings_row(db)
    tz_name = setting.timezone or "Asia/Shanghai"
    local_now = get_local_now(now, tz_name)
    today = local_now.date()
    thresholds = list(setting.advance_days or DEFAULT_ADVANCE_DAYS)

    with reminder_run_lock(db) as acquired:
        if not acquired:
            return {"status": "busy", "message": "提醒任务正在执行，请稍后重试"}

        run = ContractReminderRun(
            trigger=trigger,
            run_date=today,
            scheduled_time=(setting.send_time or "09:00") if trigger == "schedule" else None,
            started_at=datetime.utcnow(),
            status="running",
            total=0,
            sent=0,
            failed=0,
            skipped=0,
            triggered_by=user_id,
        )
        db.add(run)
        db.flush()

        if not setting.enabled and not force:
            run.status = "disabled"
            run.message = "提醒任务未启用"
            run.finished_at = datetime.utcnow()
            _finish_setting(setting, run)
            db.commit()
            return {"status": "disabled", "run_id": run.id, "message": run.message}

        entries = db.query(ContractRosterEntry).order_by(ContractRosterEntry.id).all()
        candidates = []
        skipped = 0
        for entry in entries:
            selected = select_trigger(entry.contract_end_date, thresholds, today)
            if not selected:
                continue
            dedupe_key = build_dedupe_key(entry.subject_key, entry.contract_end_date, selected["dedupe_suffix"])
            latest = latest_delivery_for_key(db, dedupe_key)
            if latest and latest.status == "sent" and latest.cancelled_at is None:
                skipped += 1
                continue
            candidates.append((entry, selected, dedupe_key, latest))

        run.total = len(candidates)
        run.skipped = skipped

        if not candidates:
            run.status = "success"
            run.message = "当前没有需要推送的合约到期提醒"
            run.finished_at = datetime.utcnow()
            _finish_setting(setting, run)
            db.commit()
            return {
                "status": "success", "run_id": run.id, "total": 0,
                "sent": 0, "failed": 0, "skipped": skipped, "message": run.message,
            }

        url = get_webhook(setting)
        if not url:
            run.status = "failed"
            run.failed = len(candidates)
            run.message = "未配置企微 Webhook 地址"
            run.finished_at = datetime.utcnow()
            _finish_setting(setting, run)
            db.commit()
            return {
                "status": "failed", "run_id": run.id, "total": len(candidates),
                "sent": 0, "failed": len(candidates), "skipped": skipped, "message": run.message,
            }

        delivery_pairs = []
        for entry, selected, dedupe_key, latest in candidates:
            delivery = latest if latest and latest.status in {"pending", "failed"} else None
            content = render_entry_content(setting, entry, today)
            if delivery:
                delivery.run_id = run.id
                delivery.entry_id = entry.id
                delivery.name = entry.name
                delivery.department = entry.department
                delivery.position_level = entry.position_level
                delivery.contract_end_date = entry.contract_end_date
                delivery.trigger_type = selected["trigger_type"]
                delivery.threshold_days = selected["threshold_days"]
                delivery.reminder_date = today
                delivery.status = "pending"
                delivery.content = content
                delivery.error = None
                delivery.cancelled_at = None
                delivery.cancelled_by = None
            else:
                delivery = ContractReminderDelivery(
                    run_id=run.id,
                    entry_id=entry.id,
                    subject_key=entry.subject_key,
                    dedupe_key=dedupe_key,
                    name=entry.name,
                    department=entry.department,
                    position_level=entry.position_level,
                    contract_end_date=entry.contract_end_date,
                    trigger_type=selected["trigger_type"],
                    threshold_days=selected["threshold_days"],
                    reminder_date=today,
                    status="pending",
                    content=content,
                )
                db.add(delivery)
            delivery_pairs.append((entry, delivery))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            run = db.query(ContractReminderRun).filter(ContractReminderRun.id == run.id).first()
            if run:
                run.status = "failed"
                run.message = "并发推送冲突，请稍后重试"
                run.finished_at = datetime.utcnow()
                db.commit()
            return {"status": "failed", "run_id": getattr(run, "id", None), "message": "并发推送冲突，请稍后重试"}

        # 重新加载本次投递记录，按消息长度拆分发送。
        deliveries = [pair[1] for pair in delivery_pairs]
        delivery_by_id = {d.id: d for d in deliveries}
        entry_by_id = {entry.id: entry for entry, _ in delivery_pairs}
        entry_order = [entry for entry, _ in delivery_pairs]
        # 用模型对象重建组合，避免 commit 后旧对象过期带来的取值问题。
        chunk_entries = [entry_by_id[e.id] for e in entry_order]
        chunks = compose_messages(setting, chunk_entries, today)
        # compose_messages 重新渲染的内容与 delivery.content 一致；按姓名/结束日期映射回投递。
        chunk_deliveries: list[tuple[str, list[ContractReminderDelivery]]] = []
        remaining = list(deliveries)
        for message, pairs in chunks:
            matched = []
            for entry, _line in pairs:
                idx = next((i for i, d in enumerate(remaining)
                            if d.entry_id == entry.id and d.contract_end_date == entry.contract_end_date), None)
                if idx is not None:
                    matched.append(remaining.pop(idx))
            chunk_deliveries.append((message, matched))

        sent = 0
        failed = 0
        errors: list[str] = []
        for message, chunk in chunk_deliveries:
            try:
                send_wecom_message(url, message, setting.message_type)
                now_utc = datetime.utcnow()
                for delivery in chunk:
                    delivery.status = "sent"
                    delivery.attempts = int(delivery.attempts or 0) + 1
                    delivery.sent_at = now_utc
                    delivery.error = None
                    sent += 1
                db.commit()
            except Exception as exc:
                err = str(exc)[:1000]
                errors.append(err)
                for delivery in chunk:
                    delivery.status = "failed"
                    delivery.attempts = int(delivery.attempts or 0) + 1
                    delivery.error = err
                    failed += 1
                db.commit()

        run.sent = sent
        run.failed = failed
        run.finished_at = datetime.utcnow()
        if failed == 0:
            run.status = "success"
            run.message = f"成功推送 {sent} 条提醒"
        elif sent == 0:
            run.status = "failed"
            run.message = f"推送失败：{errors[0] if errors else '未知错误'}"
        else:
            run.status = "partial"
            run.message = f"成功 {sent} 条，失败 {failed} 条：{errors[0] if errors else ''}"
        _finish_setting(setting, run)
        db.commit()
        return {
            "status": run.status,
            "run_id": run.id,
            "total": len(candidates),
            "sent": sent,
            "failed": failed,
            "skipped": skipped,
            "message": run.message,
        }


def worker_should_run(db, now: datetime | None = None) -> tuple[bool, ContractReminderSetting, datetime]:
    setting = get_settings_row(db)
    local_now = get_local_now(now, setting.timezone or "Asia/Shanghai")
    if not setting.enabled:
        return False, setting, local_now
    try:
        hour, minute = [int(part) for part in (setting.send_time or "09:00").split(":")]
        send_time = f"{hour:02d}:{minute:02d}"
    except Exception:
        hour, minute = 9, 0
        send_time = "09:00"
    scheduled_local = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if local_now < scheduled_local:
        return False, setting, local_now
    latest_run = db.query(ContractReminderRun).filter(
        ContractReminderRun.trigger == "schedule",
        ContractReminderRun.run_date == local_now.date(),
    ).order_by(ContractReminderRun.id.desc()).first()
    if latest_run and latest_run.scheduled_time == send_time:
        return False, setting, local_now
    return True, setting, local_now
