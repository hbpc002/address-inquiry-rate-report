import json
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault('DATABASE_URL', 'postgresql://postgres:admin123%40kf@localhost:5432/schedule_test')

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.models.database import Base, SessionLocal, engine, init_db
from app.models.user import User
from app.models.role import Role
from app.models.click_event import ClickEvent
from app.models.page_visit import PageVisit
from app.main import app
from app.core.security import get_current_user
from app.core.permissions import get_default_permissions

_admin_user = {
    "id": 1,
    "username": "admin",
    "display_name": "管理员",
    "role": "admin",
    "is_system": True,
    "permissions": "{}",
}

_user_view = {
    "id": 2,
    "username": "leader",
    "display_name": "组长",
    "role": "leader",
    "is_system": False,
    "permissions": '{"access_stats.view": true, "access_stats.view_records": true, "access_stats.view_clicks": true}',
}

_user_view_only = {
    "id": 2,
    "username": "leader",
    "display_name": "组长",
    "role": "leader",
    "is_system": False,
    "permissions": '{"access_stats.view": true}',
}

_user_records = {
    "id": 2,
    "username": "leader",
    "display_name": "组长",
    "role": "leader",
    "is_system": False,
    "permissions": '{"access_stats.view": true, "access_stats.view_records": true}',
}

_user_clicks = {
    "id": 2,
    "username": "leader",
    "display_name": "组长",
    "role": "leader",
    "is_system": False,
    "permissions": '{"access_stats.view": true, "access_stats.view_clicks": true}',
}

_user_view_all = {
    "id": 2,
    "username": "leader",
    "display_name": "组长",
    "role": "leader",
    "is_system": False,
    "permissions": '{"access_stats.view": true, "access_stats.view_records": true, "access_stats.view_clicks": true, "access_stats.view_all": true, "access_stats.export": true}',
}

_user_no_permission = {
    "id": 2,
    "username": "leader",
    "display_name": "组长",
    "role": "leader",
    "is_system": False,
    "permissions": "{}",
}


def _as(user):
    app.dependency_overrides[get_current_user] = lambda: user


app.dependency_overrides[get_current_user] = lambda: _admin_user
client = TestClient(app)


def setup_module():
    Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    try:
        for user in (
            User(id=1, username="admin", password_hash="x", display_name="管理员", role="admin", is_active=True),
            User(id=2, username="leader", password_hash="x", display_name="组长", role="leader", is_active=True),
        ):
            db.add(user)
        db.commit()
    finally:
        db.close()


def teardown_module():
    app.dependency_overrides.clear()


def _clean():
    db = SessionLocal()
    try:
        db.execute(text("DELETE FROM click_events"))
        db.execute(text("DELETE FROM page_visits"))
        db.execute(text("DELETE FROM app_configs WHERE key = 'access_stats_hide_list'"))
        db.commit()
    finally:
        db.close()


def _enter(page_key="employees", page_title="员工管理", tab_key=None, tab_title=None):
    return client.post("/api/visits/enter", json={
        "session_id": "s1",
        "page_key": page_key,
        "page_path": f"/{page_key}",
        "page_title": page_title,
        "tab_key": tab_key,
        "tab_title": tab_title,
    })


class TestPageVisits:

    def setup_method(self):
        _as(_admin_user)
        _clean()

    def test_enter_leave_and_record_duration(self):
        _as(_admin_user)
        resp = _enter()
        assert resp.status_code == 200
        visit_id = resp.json()["id"]

        db = SessionLocal()
        try:
            visit = db.query(PageVisit).filter(PageVisit.id == visit_id).first()
            visit.enter_at = datetime.now() - timedelta(seconds=120)
            db.commit()
        finally:
            db.close()

        resp = client.post(f"/api/visits/{visit_id}/leave", json={"tab_key": "active", "tab_title": "在职员工"})
        assert resp.status_code == 200
        assert resp.json()["duration_seconds"] >= 115

        resp = client.get("/api/visits/records")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        item = data["items"][0]
        assert item["username"] == "admin"
        assert item["system_role"] == "admin"
        assert item["page_title"] == "员工管理"
        assert item["tab_title"] == "在职员工"
        assert item["leave_at"] is not None

    def test_heartbeat_and_stale_close(self):
        _as(_admin_user)
        visit_id = _enter(page_key="reports", page_title="考勤报表").json()["id"]

        db = SessionLocal()
        try:
            visit = db.query(PageVisit).filter(PageVisit.id == visit_id).first()
            visit.enter_at = datetime.now() - timedelta(hours=2)
            visit.last_seen_at = datetime.now() - timedelta(hours=1)
            db.commit()
        finally:
            db.close()

        resp = client.get("/api/visits/records")
        assert resp.status_code == 200
        item = resp.json()["items"][0]
        assert item["is_open"] is False
        assert item["duration_seconds"] >= 3500

        visit_id2 = _enter(page_key="schedules", page_title="排班管理").json()["id"]
        resp = client.post(f"/api/visits/{visit_id2}/heartbeat", json={"tab_key": "x", "tab_title": "X"})
        assert resp.status_code == 200

    def test_stats_pages_users_and_export(self):
        _as(_admin_user)
        visit_id = _enter(page_key="employees", page_title="员工管理", tab_key="active", tab_title="在职员工").json()["id"]
        client.post(f"/api/visits/{visit_id}/leave")
        _enter(page_key="reports", page_title="考勤报表").json()

        db = SessionLocal()
        try:
            visit = db.query(PageVisit).filter(PageVisit.id == visit_id).first()
            visit.duration_seconds = 120
            db.commit()
        finally:
            db.close()

        stats = client.get("/api/visits/stats").json()
        assert stats["total_visits"] == 2
        assert stats["unique_users"] == 1
        assert len(stats["top_pages"]) >= 2
        assert stats["daily_trend"]
        assert stats["top_duration_users"][0]["user_id"] == 1
        assert stats["top_duration_users"][0]["avg_duration_seconds"] == 120.0
        tab_rows = [t for t in stats["tab_distribution"] if t["tab_key"] == "active"]
        assert tab_rows and tab_rows[0]["avg_duration_seconds"] == 120.0

        pages = client.get("/api/visits/pages").json()
        assert any(p["page_key"] == "employees" for p in pages)

        users = client.get("/api/visits/users").json()
        assert any(u["id"] == 1 for u in users)

        export = client.get("/api/visits/export")
        assert export.status_code == 200
        assert "访问人" in export.content.decode("utf-8-sig")

    def test_stats_extended_metrics_and_previous(self):
        _as(_admin_user)
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")

        first_id = _enter(page_key="employees", page_title="员工管理").json()["id"]
        _enter(page_key="reports", page_title="考勤报表")
        old_id = _enter(page_key="reports", page_title="考勤报表").json()["id"]

        db = SessionLocal()
        try:
            visit = db.query(PageVisit).filter(PageVisit.id == first_id).first()
            visit.duration_seconds = 120
            old = db.query(PageVisit).filter(PageVisit.id == old_id).first()
            old.enter_at = now - timedelta(days=1)
            old.last_seen_at = old.enter_at + timedelta(seconds=60)
            old.leave_at = old.last_seen_at
            old.duration_seconds = 60
            db.commit()
        finally:
            db.close()

        stats = client.get(
            "/api/visits/stats",
            params={"start_time": today, "end_time": today, "trend_granularity": "hour"},
        ).json()
        assert stats["total_visits"] == 2
        assert stats["page_count"] == 2
        assert stats["trend_granularity"] == "hour"
        assert sum(item["visits"] for item in stats["trend"]) == 2
        assert stats["previous"]["total_visits"] == 1
        assert stats["previous"]["page_count"] == 1

        multi = client.get(
            "/api/visits/stats",
            params={"start_time": yesterday, "end_time": today, "trend_granularity": "auto"},
        ).json()
        assert multi["trend_granularity"] == "day"
        assert multi["total_visits"] == 3
        assert len(multi["trend"]) == 2

        minute = client.get(
            "/api/visits/stats",
            params={"start_time": today, "end_time": today, "trend_granularity": "minute"},
        ).json()
        assert minute["trend_granularity"] == "minute"

        fallback = client.get(
            "/api/visits/stats",
            params={"start_time": yesterday, "end_time": today, "trend_granularity": "minute"},
        ).json()
        assert fallback["trend_granularity"] == "hour"

        no_compare = client.get(
            "/api/visits/stats",
            params={"start_time": today, "end_time": today, "compare": False},
        ).json()
        assert no_compare["previous"] is None

        assert client.get(
            "/api/visits/stats", params={"trend_granularity": "bogus"}
        ).status_code == 400

    def test_user_summary_grouping_and_permissions(self):
        _as(_admin_user)
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        admin_id = _enter(page_key="employees", page_title="员工管理").json()["id"]
        _enter(page_key="reports", page_title="考勤报表")
        _as(_user_view_all)
        _enter(page_key="reports", page_title="考勤报表", tab_key="daily", tab_title="日报表")

        db = SessionLocal()
        try:
            visit = db.query(PageVisit).filter(PageVisit.id == admin_id).first()
            visit.duration_seconds = 120
            db.commit()
        finally:
            db.close()

        _as(_admin_user)
        summary = client.get(
            "/api/visits/user-summary", params={"start_time": today, "end_time": today}
        ).json()
        assert summary["total"] == 2
        admin_row = next(i for i in summary["items"] if i["user_id"] == 1)
        leader_row = next(i for i in summary["items"] if i["user_id"] == 2)
        assert admin_row["visits"] == 2
        assert admin_row["top_page"]["page_key"] in {"employees", "reports"}
        assert leader_row["visits"] == 1
        assert leader_row["top_page"]["page_key"] == "reports"
        assert leader_row["top_page"]["tab_title"] == "日报表"

        _as(_user_records)
        own = client.get(
            "/api/visits/user-summary", params={"start_time": today, "end_time": today}
        ).json()
        assert own["total"] == 1
        assert own["items"][0]["user_id"] == 2

        scoped = {
            "id": 2,
            "username": "leader",
            "display_name": "组长",
            "role": "leader",
            "is_system": False,
            "permissions": '{"access_stats.view": true, "access_stats.view_records": true, "access_stats.view_all": true}',
            "data_scope_config": json.dumps({"access_stats_pages": ["Reports"]}),
        }
        _as(scoped)
        scoped_rows = client.get(
            "/api/visits/user-summary", params={"start_time": today, "end_time": today}
        ).json()
        assert scoped_rows["total"] == 1
        assert {i["user_id"] for i in scoped_rows["items"]} == {2}
        assert {i["top_page"]["page_key"] for i in scoped_rows["items"]} == {"reports"}

        _as(_user_view_only)
        assert client.get("/api/visits/user-summary").status_code == 403

    def test_data_scope_requires_view_all(self):
        _as(_admin_user)
        _enter(page_key="employees", page_title="员工管理")
        _as(_user_view)
        _enter(page_key="reports", page_title="考勤报表")

        resp = client.get("/api/visits/records")
        assert resp.status_code == 200
        assert resp.json()["total"] == 1
        assert resp.json()["items"][0]["username"] == "leader"

        resp = client.get("/api/visits/export")
        assert resp.status_code == 403

        _as(_admin_user)
        assert client.get("/api/visits/records").json()["total"] == 2

        _as(_user_view_all)
        visible = client.get("/api/visits/records").json()
        assert visible["total"] == 1
        assert visible["items"][0]["username"] == "leader"
        assert client.get("/api/visits/export").status_code == 200
        export_body = client.get("/api/visits/export").content.decode("utf-8-sig")
        assert "leader" in export_body
        assert "admin" not in export_body

    def test_no_permission_is_forbidden(self):
        _as(_user_no_permission)
        assert client.get("/api/visits/records").status_code == 403
        assert client.get("/api/visits/stats").status_code == 403
        assert client.get("/api/visits/clicks").status_code == 403

    def test_sub_permissions_split(self):
        _as(_user_view_only)
        assert client.get("/api/visits/stats").status_code == 200
        assert client.get("/api/visits/records").status_code == 403
        assert client.get("/api/visits/clicks").status_code == 403
        assert client.get("/api/visits/clicks/stats").status_code == 403
        assert client.get("/api/visits/export").status_code == 403

        _as(_user_records)
        assert client.get("/api/visits/records").status_code == 200
        assert client.get("/api/visits/clicks").status_code == 403
        assert client.get("/api/visits/export").status_code == 403

        _as(_user_clicks)
        assert client.get("/api/visits/records").status_code == 403
        assert client.get("/api/visits/clicks").status_code == 200
        assert client.get("/api/visits/clicks/stats").status_code == 200
        assert client.get("/api/visits/clicks/export").status_code == 403

    def test_page_scope_limits_statistics(self):
        _as(_admin_user)
        _enter(page_key="employees", page_title="员工管理")
        _enter(page_key="reports", page_title="考勤报表")

        scoped = {
            "id": 2,
            "username": "leader",
            "display_name": "组长",
            "role": "leader",
            "is_system": False,
            "permissions": '{"access_stats.view": true, "access_stats.view_records": true, "access_stats.view_all": true, "access_stats.export": true}',
            "data_scope_config": json.dumps({"access_stats_pages": ["Reports"]}),
        }
        _as(scoped)
        _enter(page_key="reports", page_title="考勤报表")

        records = client.get("/api/visits/records").json()
        assert records["total"] == 1
        assert records["items"][0]["page_key"] == "reports"
        assert records["items"][0]["username"] == "leader"

        stats = client.get("/api/visits/stats").json()
        assert stats["total_visits"] == 1
        assert {p["page_key"] for p in stats["top_pages"]} == {"reports"}

        pages = client.get("/api/visits/pages").json()
        assert {p["page_key"] for p in pages} == {"reports"}

        activity = client.get("/api/visits/activity").json()
        assert {r["page_key"] for r in activity["rows"]} == {"reports"}

        export = client.get("/api/visits/export")
        assert export.status_code == 200
        body = export.content.decode("utf-8-sig")
        assert "考勤报表" in body
        assert "员工管理" not in body

        _as(_admin_user)
        assert client.get("/api/visits/records").json()["total"] == 3

    def test_click_batch_grouping_and_context(self):
        _as(_admin_user)
        visit_id = _enter(page_key="reports", page_title="考勤报表", tab_key="daily", tab_title="日报表").json()["id"]
        events = []
        for idx in range(3):
            events.append({
                "session_id": "s1",
                "visit_id": visit_id,
                "page_key": "reports",
                "page_path": "/reports",
                "page_title": "考勤报表",
                "tab_key": "daily",
                "tab_title": "日报表",
                "event_key": "reports.export",
                "event_label": "导出",
                "event_context": {"row": "E001", "index": idx},
                "event_type": "click",
            })
        events.append({
            "session_id": "s1",
            "visit_id": visit_id,
            "page_key": "reports",
            "page_title": "考勤报表",
            "event_key": "chart:reports.daily_trend:出勤",
            "event_label": "图表-日报表-每日出勤趋势-12-05",
            "event_context": {"seriesName": "出勤", "name": "12-05", "dataIndex": 1},
            "event_type": "chart",
        })

        resp = client.post("/api/visits/clicks", json={"events": events})
        assert resp.status_code == 200
        assert resp.json()["inserted"] == 4

        grouped = client.get("/api/visits/clicks", params={"group_by": "user_event"}).json()
        assert grouped["total"] == 2
        export_row = next(i for i in grouped["items"] if i["event_key"] == "reports.export")
        assert export_row["click_count"] == 3

        by_event = client.get("/api/visits/clicks", params={"group_by": "event"}).json()
        assert by_event["total"] == 2

        detail = client.get("/api/visits/clicks", params={"group_by": "detail"}).json()
        assert detail["total"] == 4
        assert any(i["event_context"] == {"row": "E001", "index": 0} for i in detail["items"])

        click_stats = client.get("/api/visits/clicks/stats").json()
        assert click_stats["total_clicks"] == 4
        assert click_stats["unique_users"] == 1
        top_event = click_stats["top_events"][0]
        assert top_event["event_key"] == "reports.export"
        assert top_event["page_title"] == "考勤报表"
        assert top_event["tab_title"] == "日报表"
        assert click_stats["top_charts"][0]["event_key"].startswith("chart:")
        assert click_stats["top_charts"][0]["page_title"] == "考勤报表"

        export = client.get("/api/visits/clicks/export")
        assert export.status_code == 200
        assert "点击功能" in export.content.decode("utf-8-sig")

    def test_visit_and_click_payloads_strip_nul(self):
        _as(_admin_user)
        enter_res = client.post("/api/visits/enter", json={
            "session_id": "s1\x00",
            "page_key": "reports\x00",
            "page_path": "/reports\x00",
            "page_title": "考勤报\x00表",
            "tab_key": "daily\x00",
            "tab_title": "日报\x00表",
        })
        assert enter_res.status_code == 200
        visit_id = enter_res.json()["id"]

        leave_res = client.post(f"/api/visits/{visit_id}/leave", json={
            "tab_key": "active\x00",
            "tab_title": "在职\x00员工",
        })
        assert leave_res.status_code == 200
        heartbeat_res = client.post(f"/api/visits/{visit_id}/heartbeat", json={
            "tab_key": "heartbeat\x00",
            "tab_title": "心跳\x00",
        })
        assert heartbeat_res.status_code == 200
        tab_res = client.post(f"/api/visits/{visit_id}/tab", json={
            "tab_key": "tab\x00",
            "tab_title": "页签\x00",
        })
        assert tab_res.status_code == 200

        clicks_res = client.post("/api/visits/clicks", json={"events": [
            {
                "session_id": "s1\x00",
                "visit_id": visit_id,
                "page_key": "reports\x00",
                "page_path": "/reports\x00",
                "page_title": "考勤报\x00表",
                "tab_key": "daily\x00",
                "tab_title": "日报\x00表",
                "event_key": "reports\x00.export",
                "event_label": "导出\x00",
                "event_context": {
                    "row\x00": "E\x001",
                    "nested": ["\x00值", {"deep": "a\x00b"}],
                    "keep": "x\u0001y",
                },
                "event_type": "click\x00",
            },
            {
                "session_id": "s1",
                "visit_id": visit_id,
                "page_key": "reports",
                "event_key": "\x00",
                "event_label": "忽略",
            },
        ]})
        assert clicks_res.status_code == 200
        assert clicks_res.json()["inserted"] == 1

        db = SessionLocal()
        try:
            visit = db.query(PageVisit).filter(PageVisit.id == visit_id).first()
            assert visit.session_id == "s1"
            assert visit.page_key == "reports"
            assert visit.page_path == "/reports"
            assert visit.page_title == "考勤报表"
            assert visit.tab_key == "tab"
            assert visit.tab_title == "页签"
            assert visit.username == "admin"
            assert visit.display_name == "管理员"
            assert visit.system_role == "admin"

            clicks = db.query(ClickEvent).all()
            assert len(clicks) == 1
            click = clicks[0]
            assert click.session_id == "s1"
            assert click.page_key == "reports"
            assert click.page_path == "/reports"
            assert click.page_title == "考勤报表"
            assert click.tab_key == "daily"
            assert click.tab_title == "日报表"
            assert click.event_key == "reports.export"
            assert click.event_label == "导出"
            assert click.event_type == "click"
            assert click.username == "admin"
            assert click.event_context == {
                "row": "E1",
                "nested": ["值", {"deep": "ab"}],
                "keep": "x\u0001y",
            }
            assert "\x00" not in json.dumps(click.event_context, ensure_ascii=False)
        finally:
            db.close()

    def test_active_activity_and_person_activity(self):
        _as(_admin_user)
        now = datetime.now()
        yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        today = now.strftime("%Y-%m-%d")

        old_id = _enter(page_key="employees", page_title="员工管理", tab_key="active", tab_title="在职员工").json()["id"]
        client.post(f"/api/visits/{old_id}/leave")
        db = SessionLocal()
        try:
            visit = db.query(PageVisit).filter(PageVisit.id == old_id).first()
            visit.enter_at = now - timedelta(days=1, seconds=300)
            visit.last_seen_at = visit.enter_at + timedelta(seconds=300)
            visit.leave_at = visit.last_seen_at
            visit.duration_seconds = 300
            db.commit()
        finally:
            db.close()

        active_id = _enter(page_key="reports", page_title="考勤报表", tab_key="daily", tab_title="日报表").json()["id"]

        active = client.get("/api/visits/active").json()
        assert active["total"] == 1
        assert active["items"][0]["page_key"] == "reports"
        assert active["items"][0]["duration_seconds"] >= 0

        today_activity = client.get(
            "/api/visits/activity", params={"start_time": today, "end_time": today}
        ).json()
        assert today_activity["granularity"] == "hour"
        assert any(r["page_key"] == "reports" for r in today_activity["rows"])

        yesterday_activity = client.get(
            "/api/visits/activity",
            params={"start_time": yesterday, "end_time": yesterday, "dimension": "page"},
        ).json()
        row = next(r for r in yesterday_activity["rows"] if r["page_key"] == "employees")
        assert row["visits"] == 1
        assert row["duration_seconds"] == 300

        user_activity = client.get(
            "/api/visits/activity",
            params={"start_time": yesterday, "end_time": yesterday, "dimension": "user"},
        ).json()
        assert any(r.get("user_id") == 1 for r in user_activity["rows"])

        client.post("/api/visits/clicks", json={"events": [{
            "session_id": "s1",
            "visit_id": active_id,
            "page_key": "reports",
            "page_title": "考勤报表",
            "tab_key": "daily",
            "tab_title": "日报表",
            "event_key": "reports.export",
            "event_label": "导出",
            "event_type": "click",
        }]})
        person = client.get(
            "/api/visits/person-activity", params={"start_time": today, "end_time": today}
        ).json()
        reports_row = next(i for i in person["items"] if i["page_key"] == "reports")
        assert reports_row["visits"] == 1
        assert reports_row["click_count"] == 1
        assert reports_row["events"][0]["label"] == "导出"

        _as(_user_records)
        _enter(page_key="reports", page_title="考勤报表")
        own = client.get(
            "/api/visits/person-activity", params={"start_time": today, "end_time": today}
        ).json()
        assert own["total"] == 1
        assert "events" not in own["items"][0]
        assert "click_count" not in own["items"][0]

        _as(_user_view_only)
        assert client.get("/api/visits/person-activity").status_code == 403

    def test_click_ranking_keeps_page_path(self):
        _as(_admin_user)
        events = [
            {
                "session_id": "s1",
                "page_key": "employees",
                "page_title": "员工管理",
                "tab_key": "active",
                "tab_title": "在职员工",
                "event_key": "common.query",
                "event_label": "查询",
                "event_type": "click",
            },
            {
                "session_id": "s1",
                "page_key": "reports",
                "page_title": "考勤报表",
                "tab_key": "daily",
                "tab_title": "日报表",
                "event_key": "common.query",
                "event_label": "查询",
                "event_type": "click",
            },
        ]
        assert client.post("/api/visits/clicks", json={"events": events}).status_code == 200

        stats = client.get("/api/visits/clicks/stats").json()
        rows = [e for e in stats["top_events"] if e["event_key"] == "common.query"]
        assert len(rows) == 2
        assert {(r["page_key"], r["tab_key"]) for r in rows} == {
            ("employees", "active"),
            ("reports", "daily"),
        }
        assert all(r["page_title"] and r["tab_title"] for r in rows)

    def test_default_permissions_do_not_hardcode_manager(self):
        manager_perms = get_default_permissions("manager")
        user_perms = get_default_permissions("user")
        admin_perms = get_default_permissions("admin")
        assert manager_perms["access_stats.view"] is False
        assert manager_perms["access_stats.view_records"] is False
        assert manager_perms["access_stats.view_clicks"] is False
        assert manager_perms["access_stats.view_all"] is False
        assert admin_perms["access_stats.view_records"] is True
        assert admin_perms["access_stats.view_clicks"] is True
        assert manager_perms["access_stats.export"] is False
        assert user_perms["access_stats.view"] is False
        assert admin_perms["access_stats.view"] is True

    def test_hidden_roles_and_users_are_invisible_to_non_admin(self):
        _as(_admin_user)
        _enter(page_key="employees", page_title="员工管理")

        db = SessionLocal()
        try:
            db.add(Role(id=3, name="observer", description="观察员", permissions="{}"))
            db.add(User(
                id=3,
                username="observer",
                password_hash="x",
                display_name="观察员",
                role="observer",
                role_id=3,
                is_active=True,
            ))
            db.commit()
        finally:
            db.close()

        observer = {
            "id": 3,
            "username": "observer",
            "display_name": "观察员",
            "role": "observer",
            "is_system": False,
            "permissions": '{"access_stats.view": true, "access_stats.view_records": true, "access_stats.view_all": true}',
        }
        _as(observer)
        _enter(page_key="reports", page_title="考勤报表")

        _as(_user_view_all)
        _enter(page_key="reports", page_title="考勤报表")
        assert client.get("/api/visits/hide-list").status_code == 403
        assert client.put("/api/visits/hide-list", json={}).status_code == 403

        _as(_admin_user)
        resp = client.put(
            "/api/visits/hide-list",
            json={"role_ids": [3], "user_ids": [2]},
        )
        assert resp.status_code == 200
        assert resp.json()["role_ids"] == [3]
        assert resp.json()["user_ids"] == [2]
        config = client.get("/api/visits/hide-list")
        assert config.status_code == 200
        assert {role["id"] for role in config.json()["roles"]} == {3}
        assert any(user["id"] == 3 for user in config.json()["users"])

        _as(_user_view_all)
        visible = client.get("/api/visits/records").json()
        assert visible["total"] == 1
        assert visible["items"][0]["user_id"] == 2
        users = client.get("/api/visits/users").json()
        assert {item["id"] for item in users} == {2}

        _as(_admin_user)
        assert client.get("/api/visits/records").json()["total"] == 3
        all_users = client.get("/api/visits/users").json()
        assert {item["id"] for item in all_users} == {1, 2, 3}
