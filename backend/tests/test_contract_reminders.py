import io
import os
import sys
from copy import copy
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from openpyxl.utils.datetime import to_excel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:admin123%40kf@localhost:5432/schedule_test")

from app.core.permissions import get_default_permissions
from app.core.security import get_current_user
from app.main import app
from app.models.contract_reminder import (
    ContractReminderDelivery,
    ContractReminderRun,
    ContractReminderSetting,
    ContractRosterEntry,
    ContractRosterImport,
)
from app.models.database import Base, SessionLocal, engine
from app.models.operation_log import OperationLog
from app.models.user import User
from app.services import contract_reminders as service
from app.services.contract_rosters import (
    FIELD_CATALOG,
    TEMPLATE_PATH,
    derive_entry_fields,
    export_roster_workbook,
    parse_contract_end,
    parse_roster_workbook,
)
from app.services.contract_reminders import (
    DEFAULT_CONTENT,
    DEFAULT_TITLE,
    select_trigger,
    set_webhook,
    validate_webhook_url,
)

ADMIN = {"id": 1, "username": "admin", "role": "admin", "is_system": True, "permissions": "{}"}
app.dependency_overrides[get_current_user] = lambda: ADMIN
client = TestClient(app)

TEST_WEBHOOK = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test-key-12345678"


def _clean_db():
    db = SessionLocal()
    try:
        db.query(ContractReminderDelivery).delete()
        db.query(ContractReminderRun).delete()
        db.query(ContractReminderSetting).delete()
        db.query(ContractRosterEntry).delete()
        db.query(ContractRosterImport).delete()
        db.query(OperationLog).filter(OperationLog.target_table == "contract_reminder").delete()
        db.commit()
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def _setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.id == 1).first():
            db.add(User(id=1, username="contract_admin", password_hash="x", role="admin", is_active=True))
            db.commit()
    finally:
        db.close()
    yield
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture(autouse=True)
def _clean_each():
    _clean_db()
    yield
    _clean_db()


def _make_upload(rows):
    wb = load_workbook(TEMPLATE_PATH)
    ws = wb.worksheets[0]
    base_styles = {col: copy(ws.cell(3, col)._style) for col in range(1, 43)}
    for index, values in enumerate(rows):
        row_idx = 3 + index
        if index > 0:
            ws.insert_rows(row_idx)
        for field in FIELD_CATALOG:
            cell = ws.cell(row_idx, field["col"])
            cell._style = copy(base_styles[field["col"]])
            cell.value = values.get(field["key"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _add_entry(db, **data):
    base = {"name": "测试员工", "contract_end_time": ""}
    base.update(data)
    entry = ContractRosterEntry(**derive_entry_fields(base))
    db.add(entry)
    db.flush()
    return entry


def test_long_term_contract_is_recognized():
    kind, end_date, raw = parse_contract_end("无固定期限")
    assert kind == "open_ended"
    assert end_date is None
    assert raw == "无固定期限"
    assert parse_contract_end("2028.08.06")[0:2] == ("fixed", date(2028, 8, 6))
    assert parse_contract_end("bad-date")[0] == "invalid"


def test_select_trigger_tiers_and_expired_repeats_daily():
    today = date(2026, 1, 10)
    thresholds = [60, 30, 7, 0]
    assert select_trigger(today + timedelta(days=61), thresholds, today) is None
    t60 = select_trigger(today + timedelta(days=60), thresholds, today)
    assert (t60["trigger_type"], t60["threshold_days"]) == ("threshold", 60)
    t30 = select_trigger(today + timedelta(days=30), thresholds, today)
    assert t30["threshold_days"] == 30
    t7 = select_trigger(today + timedelta(days=7), thresholds, today)
    assert t7["threshold_days"] == 7
    t0 = select_trigger(today, thresholds, today)
    assert t0["threshold_days"] == 0
    expired1 = select_trigger(today - timedelta(days=1), thresholds, today)
    expired2 = select_trigger(today - timedelta(days=1), thresholds, today + timedelta(days=1))
    assert expired1["trigger_type"] == "expired"
    assert expired1["dedupe_suffix"] != expired2["dedupe_suffix"]


def test_worker_runs_once_per_day_when_enabled():
    db = SessionLocal()
    try:
        setting = service.get_settings_row(db)
        setting.enabled = False
        db.commit()
        now = datetime(2026, 3, 1, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        assert service.worker_should_run(db, now=now)[0] is False

        setting.enabled = True
        setting.send_time = "09:00"
        db.commit()
        before = datetime(2026, 3, 1, 8, 59, tzinfo=ZoneInfo("Asia/Shanghai"))
        assert service.worker_should_run(db, now=before)[0] is False
        assert service.worker_should_run(db, now=now)[0] is True

        db.add(ContractReminderRun(
            trigger="schedule", run_date=date(2026, 3, 1), scheduled_time="09:00", status="success",
        ))
        db.commit()
        assert service.worker_should_run(db, now=now)[0] is False
    finally:
        db.close()


def test_worker_reruns_when_daily_send_time_changes():
    db = SessionLocal()
    try:
        setting = service.get_settings_row(db)
        setting.enabled = True
        setting.send_time = "10:30"
        db.add(ContractReminderRun(
            trigger="schedule", run_date=date(2026, 3, 1), scheduled_time="10:30", status="success",
            # 故意写入服务器本地时间风格的 started_at，验证判断不再依赖时间戳时区。
            started_at=datetime(2026, 3, 1, 10, 30),
        ))
        db.commit()

        after_old_run = datetime(2026, 3, 1, 10, 31, tzinfo=ZoneInfo("Asia/Shanghai"))
        assert service.worker_should_run(db, now=after_old_run)[0] is False

        setting.send_time = "10:32"
        db.commit()
        assert service.worker_should_run(db, now=after_old_run)[0] is False
        at_new_time = datetime(2026, 3, 1, 10, 32, tzinfo=ZoneInfo("Asia/Shanghai"))
        assert service.worker_should_run(db, now=at_new_time)[0] is True

        result = service.run_due_reminders(db, trigger="schedule", now=at_new_time)
        assert result["status"] == "success"
        latest_run = db.query(ContractReminderRun).order_by(ContractReminderRun.id.desc()).first()
        assert latest_run.scheduled_time == "10:32"
        assert service.worker_should_run(db, now=at_new_time)[0] is False
    finally:
        db.close()


def test_worker_does_not_skip_legacy_run_without_scheduled_time():
    db = SessionLocal()
    try:
        setting = service.get_settings_row(db)
        setting.enabled = True
        setting.send_time = "10:00"
        db.add(ContractReminderRun(
            trigger="schedule", run_date=date(2026, 3, 1), status="success",
            started_at=datetime(2026, 3, 1, 10, 0),
        ))
        db.commit()
        now = datetime(2026, 3, 1, 10, 1, tzinfo=ZoneInfo("Asia/Shanghai"))
        assert service.worker_should_run(db, now=now)[0] is True
    finally:
        db.close()


def test_excel_serial_start_date_import_and_edit_preserves_value():
    start_serial = to_excel(datetime(2023, 5, 23))
    content = _make_upload([{
        "seq": 1, "name": "日期员工", "contract_start_date": start_serial,
        "contract_end_time": "2026-12-31", "id_card": "450100199001010099",
    }])
    parsed = parse_roster_workbook(content)
    assert parsed["valid_rows"] == 1
    data = parsed["rows"][0]["data"]
    assert data["contract_start_date"] == "2023-05-23"
    assert parse_contract_end(to_excel(datetime(2026, 12, 31))) == (
        "fixed", date(2026, 12, 31), "2026-12-31",
    )

    db = SessionLocal()
    try:
        entry = ContractRosterEntry(**derive_entry_fields(data))
        db.add(entry)
        db.commit()
        entry_id = entry.id
    finally:
        db.close()

    resp = client.put(
        f"/api/contract-reminders/entries/{entry_id}",
        json={"data": {**data, "contract_end_time": "2027-01-15"}},
    )
    assert resp.status_code == 200, resp.text
    resp = client.get("/api/contract-reminders/entries", params={"search": "日期员工"})
    assert resp.status_code == 200
    item = next(row for row in resp.json()["items"] if row["id"] == entry_id)
    assert item["data"]["contract_start_date"] == "2023-05-23"


def test_template_import_and_export_roundtrip():
    today = date.today()
    content = _make_upload([
        {
            "seq": 1, "name": "张三", "city": "南宁市", "department": "客服部",
            "position_level": "客服代表", "contract_end_time": (today + timedelta(days=30)).strftime("%Y.%m.%d"),
            "id_card": "450100199001010011", "phone": "13800000001", "salary": 5000,
        },
        {
            "seq": 2, "name": "李四", "department": "客服部", "position_level": "班长",
            "contract_end_time": "无固定期限", "id_card": "450100198501010022",
        },
        {
            "seq": 3, "name": "王五", "department": "技术部", "position_level": "工程师",
            "contract_end_time": "not-a-date", "id_card": "450100199201010033",
        },
    ])
    parsed = parse_roster_workbook(content)
    assert parsed["valid_rows"] == 3
    assert parsed["skipped_rows"] == 0
    assert parsed["warning_rows"] == 1
    kinds = [row["contract_kind"] for row in parsed["rows"]]
    assert kinds == ["fixed", "open_ended", "invalid"]

    entries = [SimpleNamespace(data=row["data"]) for row in parsed["rows"]]
    exported = export_roster_workbook(entries)
    wb = load_workbook(io.BytesIO(exported), data_only=True)
    ws = wb.worksheets[0]
    assert ws["B3"].value == "张三"
    assert ws["L3"].value == (today + timedelta(days=30)).strftime("%Y.%m.%d")
    assert ws["B4"].value == "李四"
    assert ws["L4"].value == "无固定期限"
    assert ws["L2"].value == "合同终止时间"
    assert len(ws.merged_cells.ranges) == 34
    assert ws["C1"].comment is not None
    assert ws["O3"].value in (None, "")


def test_default_permissions_do_not_expose_contract_roster():
    manager = get_default_permissions("manager")
    user = get_default_permissions("user")
    admin = get_default_permissions("admin")
    assert manager["contract_reminders.view"] is False
    assert user["contract_reminders.view"] is False
    assert admin["contract_reminders.view"] is True
    assert admin["contract_reminders.settings"] is True


def test_webhook_validation_and_encryption():
    with pytest.raises(ValueError):
        validate_webhook_url("http://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc")
    with pytest.raises(ValueError):
        validate_webhook_url("https://evil.example.com/cgi-bin/webhook/send?key=abc")
    assert validate_webhook_url(TEST_WEBHOOK) == TEST_WEBHOOK

    setting = ContractReminderSetting()
    set_webhook(setting, TEST_WEBHOOK)
    assert setting.webhook_url_encrypted != TEST_WEBHOOK
    assert "test-key-12345678" not in (setting.webhook_url_masked or "")
    assert "****" in setting.webhook_url_masked
    assert service.get_webhook(setting) == TEST_WEBHOOK


def test_run_reminders_dedupes_same_day_and_repeats_after_expiry(monkeypatch):
    db = SessionLocal()
    captured = []
    try:
        setting = service.get_settings_row(db)
        setting.enabled = True
        setting.advance_days = [60, 30]
        setting.content_template = DEFAULT_CONTENT
        set_webhook(setting, TEST_WEBHOOK)
        today = date(2026, 3, 1)
        expired = _add_entry(
            db, name="已到期员工", department="客服部", position_level="客服代表",
            contract_end_time="2026.02.20", id_card="450100199001010011",
        )
        due = _add_entry(
            db, name="即将到期员工", department="客服部", position_level="班长",
            contract_end_time="2026.03.31", id_card="450100199001010022",
        )
        _add_entry(
            db, name="长期员工", department="客服部", position_level="主管",
            contract_end_time="无固定期限", id_card="450100199001010033",
        )
        db.commit()

        def fake_send(url, content, message_type="text"):
            captured.append((url, content, message_type))
            return {"errcode": 0}

        monkeypatch.setattr(service, "send_wecom_message", fake_send)

        now1 = datetime(2026, 3, 1, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        result1 = service.run_due_reminders(db, trigger="manual", now=now1, force=True)
        assert result1["status"] == "success"
        assert result1["sent"] == 2
        assert result1["failed"] == 0
        assert len(captured) == 1
        assert "已到期员工" in captured[0][1]
        assert "即将到期员工" in captured[0][1]
        assert "已到期9天" in captured[0][1]
        assert "长期员工" not in captured[0][1]

        result2 = service.run_due_reminders(db, trigger="manual", now=now1, force=True)
        assert result2["sent"] == 0
        assert result2["skipped"] == 2
        assert len(captured) == 1

        now2 = datetime(2026, 3, 2, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        result3 = service.run_due_reminders(db, trigger="manual", now=now2, force=True)
        assert result3["sent"] == 1
        assert len(captured) == 2
        assert "已到期员工" in captured[1][1]
        assert "即将到期员工" not in captured[1][1]

        # 续签更新合同终止时间后，旧到期日的重复提醒立即停止，新日期重新按档位计算。
        expired.contract_end_date = date(2027, 3, 1)
        expired.contract_end_raw = "2027.03.01"
        expired.data = {**(expired.data or {}), "contract_end_time": "2027.03.01"}
        db.commit()
        now3 = datetime(2026, 3, 3, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        result4 = service.run_due_reminders(db, trigger="manual", now=now3, force=True)
        assert result4["sent"] == 0
    finally:
        db.close()


def test_cancel_mark_keeps_history_and_resends_once(monkeypatch):
    db = SessionLocal()
    captured = []
    today = service.get_today()
    try:
        setting = service.get_settings_row(db)
        setting.enabled = True
        setting.advance_days = [30]
        setting.content_template = DEFAULT_CONTENT
        set_webhook(setting, TEST_WEBHOOK)
        db.commit()

        entry = _add_entry(
            db, name="取消标记员工", department="客服部", position_level="客服代表",
            contract_end_time=(today + timedelta(days=30)).strftime("%Y-%m-%d"),
            id_card="450100199001010077",
        )
        db.commit()
        entry_id = entry.id

        # 尚未推送时不能取消标记。
        resp = client.post(f"/api/contract-reminders/entries/{entry_id}/reminder-mark/cancel")
        assert resp.status_code == 400

        def fake_send(url, content, message_type="text"):
            captured.append(content)
            return {"errcode": 0}

        monkeypatch.setattr(service, "send_wecom_message", fake_send)
        now = datetime.combine(today, service.time(9, 0), tzinfo=ZoneInfo("Asia/Shanghai"))
        result = service.run_due_reminders(db, trigger="manual", now=now, force=True)
        assert result["sent"] == 1

        resp = client.get("/api/contract-reminders/entries")
        assert resp.status_code == 200
        item = next(row for row in resp.json()["items"] if row["id"] == entry_id)
        assert item["reminder_mark"]["status"] == "sent"
        assert item["reminder_mark"]["sent"] is True
        assert item["reminder_mark"]["sent_at"] is not None

        resp = client.post(f"/api/contract-reminders/entries/{entry_id}/reminder-mark/cancel")
        assert resp.status_code == 200, resp.text
        assert resp.json()["trigger_type"] == "threshold"
        assert resp.json()["threshold_days"] == 30

        resp = client.get("/api/contract-reminders/entries")
        item = next(row for row in resp.json()["items"] if row["id"] == entry_id)
        assert item["reminder_mark"]["status"] == "cancelled"
        assert item["reminder_mark"]["sent"] is False
        assert item["reminder_mark"]["cancelled_at"] is not None

        # 取消后下一次执行会新建一条投递记录，历史记录仍保留并处于已取消状态。
        result = service.run_due_reminders(db, trigger="manual", now=now, force=True)
        assert result["sent"] == 1
        deliveries = db.query(ContractReminderDelivery).order_by(ContractReminderDelivery.id.asc()).all()
        assert len(deliveries) == 2
        assert deliveries[0].status == "sent" and deliveries[0].cancelled_at is not None
        assert deliveries[1].status == "sent" and deliveries[1].cancelled_at is None
        assert len(captured) == 2

        result = service.run_due_reminders(db, trigger="manual", now=now, force=True)
        assert result["sent"] == 0
        assert result["skipped"] == 1

        resp = client.get("/api/contract-reminders/deliveries")
        assert resp.status_code == 200
        assert resp.json()["total"] == 2
        assert resp.json()["items"][0]["sent_at_display"] is not None
        resp = client.get("/api/contract-reminders/deliveries", params={"status": "cancelled"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1
        assert resp.json()["items"][0]["mark_status"] == "cancelled"
        assert resp.json()["items"][0]["cancelled_at_display"] is not None

        resp = client.get("/api/contract-reminders/audit-logs")
        assert any(row["operation_type"] == "cancel_contract_reminder_mark" for row in resp.json()["items"])
    finally:
        db.close()


def test_failed_delivery_is_reused_for_retry(monkeypatch):
    db = SessionLocal()
    today = service.get_today()
    try:
        setting = service.get_settings_row(db)
        setting.enabled = True
        setting.advance_days = [10]
        set_webhook(setting, TEST_WEBHOOK)
        _add_entry(
            db, name="重试员工", contract_end_time=(today + timedelta(days=10)).strftime("%Y-%m-%d"),
            id_card="450100199001010088",
        )
        db.commit()
        now = datetime.combine(today, service.time(9, 0), tzinfo=ZoneInfo("Asia/Shanghai"))

        def fail_send(url, content, message_type="text"):
            raise RuntimeError("temporary failure")

        monkeypatch.setattr(service, "send_wecom_message", fail_send)
        result = service.run_due_reminders(db, trigger="manual", now=now, force=True)
        assert result["failed"] == 1
        deliveries = db.query(ContractReminderDelivery).all()
        assert len(deliveries) == 1
        assert deliveries[0].status == "failed"

        def ok_send(url, content, message_type="text"):
            return {"errcode": 0}

        monkeypatch.setattr(service, "send_wecom_message", ok_send)
        result = service.run_due_reminders(db, trigger="manual", now=now, force=True)
        assert result["sent"] == 1
        db.refresh(deliveries[0])
        assert db.query(ContractReminderDelivery).count() == 1
        assert deliveries[0].status == "sent"
        assert deliveries[0].attempts == 2
    finally:
        db.close()


def test_entries_can_sort_by_contract_end_time_nulls_last():
    today = service.get_today()
    db = SessionLocal()
    try:
        _add_entry(db, name="较早到期", contract_end_time=(today + timedelta(days=10)).strftime("%Y-%m-%d"))
        _add_entry(db, name="较晚到期", contract_end_time=(today + timedelta(days=40)).strftime("%Y-%m-%d"))
        _add_entry(db, name="长期", contract_end_time="无固定期限")
        db.commit()
    finally:
        db.close()

    resp = client.get("/api/contract-reminders/entries", params={
        "sort_by": "contract_end_time", "sort_order": "asc",
    })
    assert resp.status_code == 200
    assert [row["name"] for row in resp.json()["items"]] == ["较早到期", "较晚到期", "长期"]

    resp = client.get("/api/contract-reminders/entries", params={
        "sort_by": "contract_end_time", "sort_order": "desc",
    })
    assert resp.status_code == 200
    assert [row["name"] for row in resp.json()["items"]] == ["较晚到期", "较早到期", "长期"]


def test_import_api_export_and_settings(monkeypatch):
    today = service.get_today()
    content = _make_upload([
        {
            "seq": 1, "name": "赵一", "city": "南宁市", "department": "客服部",
            "position_level": "客服代表", "contract_end_time": (today + timedelta(days=60)).strftime("%Y-%m-%d"),
            "id_card": "450100199001010011",
        },
        {
            "seq": 2, "name": "钱二", "city": "桂林市", "department": "客服部",
            "position_level": "班长", "contract_end_time": "无固定期限",
            "id_card": "450100199001010022",
        },
    ])

    resp = client.post("/api/contract-reminders/import/preview", files={"file": ("roster.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert resp.status_code == 200, resp.text
    preview = resp.json()
    assert preview["valid_rows"] == 2
    assert preview["preview"][1]["contract_kind"] == "open_ended"

    resp = client.post("/api/contract-reminders/import", files={"file": ("roster.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert resp.status_code == 200, resp.text
    assert resp.json()["imported_rows"] == 2

    resp = client.get("/api/contract-reminders/entries")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert [item["name"] for item in items] == ["赵一", "钱二"]
    assert items[1]["contract_kind_label"] == "长期合约"
    assert items[1]["contract_end_raw"] == "无固定期限"
    assert items[0]["days_remaining"] == 60

    resp = client.get("/api/contract-reminders/export")
    assert resp.status_code == 200
    wb = load_workbook(io.BytesIO(resp.content), data_only=True)
    ws = wb.worksheets[0]
    assert ws["B3"].value == "赵一"
    assert ws["B4"].value == "钱二"
    assert ws["L4"].value == "无固定期限"

    captured = []
    def fake_send(url, message, message_type="text"):
        captured.append((url, message, message_type))
        return {"errcode": 0}
    monkeypatch.setattr(service, "send_wecom_message", fake_send)

    settings_payload = {
        "enabled": True,
        "advance_days": [60, 30, 7],
        "send_time": "09:00",
        "message_type": "text",
        "title": DEFAULT_TITLE,
        "content_template": DEFAULT_CONTENT,
        "webhook_url": TEST_WEBHOOK,
    }
    resp = client.put("/api/contract-reminders/settings", json=settings_payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["has_webhook"] is True
    assert data["webhook_masked"].startswith("https://qyapi.weixin.qq.com/")
    assert "test-key-12345678" not in data["webhook_masked"]
    assert "webhook_url" not in data

    resp = client.post("/api/contract-reminders/settings/test")
    assert resp.status_code == 200, resp.text
    assert captured and "测试员工" in captured[-1][1]

    resp = client.post("/api/contract-reminders/run-now")
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["sent"] == 1
    assert "赵一" in captured[-1][1]
    assert "钱二" not in captured[-1][1]

    # 同一天再次执行不会重复发送。
    resp = client.post("/api/contract-reminders/run-now")
    assert resp.status_code == 200
    assert resp.json()["sent"] == 0
    assert resp.json()["skipped"] == 1

    resp = client.get("/api/contract-reminders/stats")
    assert resp.status_code == 200
    stats = resp.json()
    assert stats["cards"]["long_term"] == 1
    assert stats["delivery_summary"]["sent"] >= 1

    resp = client.get("/api/contract-reminders/deliveries")
    assert resp.status_code == 200
    assert resp.json()["total"] >= 1
    assert resp.json()["items"][0]["name"] == "赵一"

    resp = client.get("/api/contract-reminders/audit-logs")
    assert resp.status_code == 200
    assert resp.json()["total"] >= 1
