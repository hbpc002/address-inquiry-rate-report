"""旧页面固定热线运营组范围，营销/员工页面仍按部门组隔离。"""
import io
import os
from datetime import date, datetime, time
from pathlib import Path
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'backend'
sys.path.insert(0, str(BASE))

from app.models.database import Base, get_db
from app.models.checkin import Checkin
from app.models.daily_report import DailyReport
from app.models.employee import Employee
from app.models.role import Role
from app.models.schedule import Schedule
from app.models.seamless_order import SeamlessOrder
from app.models.training_record import TrainingRecord
from app.models.user import User
from app.models.workload import Workload
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.main import app

TEST_DB_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://postgres:admin123%40kf@localhost:5432/schedule_test",
)
engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)

HOTLINE = settings.LEGACY_SCOPE_DEPT_PATH
DEPT_A = f"{HOTLINE}>>A部门"
DEPT_A2 = f"{DEPT_A}>>A2子部门"
DEPT_B = "广西分公司>>省中心>>客户服务营销中心>>市场部>>B部门"
DAY = date(2026, 11, 2)
TEAM_A = "热线一班"
TEAM_B = "市场一班"


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        role = Role(
            name="legacy_dept_role",
            data_scope="dept",
            employee_write_scope="dept",
            permissions=(
                '{"dashboard.view": true, "reports.view": true, "reports.export": true, '
                '"reports.dashboard_export": true, "reports.recalculate": true, '
                '"checkins.view": true, "checkins.upload": true, "checkins.delete": true, "checkin_report.view": true, '
                '"checkin_report.export": true, "schedules.view": true, "schedules.create": true, '
                '"schedules.upload": true, "schedules.edit": true, "schedules.delete": true, "workload.view": true, '
                '"workload.upload": true, "workload.delete": true, "workload_report.view": true, '
                '"workload_report.export": true, "broadband.view": true, "broadband.upload": true, "broadband.delete": true, '
                '"broadband_report.view": true, "broadband_report.export": true, '
                '"training_records.view": true, "training_records.create": true, '
                '"training_records.delete": true, "employees.view": true}'
            ),
        )
        db.add(role)
        db.commit()

        dept_user = User(
            username="legacy_dept_user",
            password_hash=get_password_hash("pass"),
            display_name="市场部用户",
            dept=DEPT_B,
            role=role.name,
            role_id=role.id,
        )
        admin = User(
            username="legacy_admin",
            password_hash=get_password_hash("pass"),
            display_name="管理员",
            role="admin",
        )
        db.add_all([dept_user, admin])
        db.commit()

        emp_a = Employee(
            emp_no="HOT001", name="热线员工", team=TEAM_A, dept=DEPT_A,
            role="组员", status="在职",
        )
        emp_a2 = Employee(
            emp_no="HOT002", name="热线子部门员工", team=TEAM_A, dept=DEPT_A2,
            role="组员", status="在职",
        )
        emp_b = Employee(
            emp_no="MKT001", name="市场部员工", team=TEAM_B, dept=DEPT_B,
            role="组员", status="在职",
        )
        db.add_all([emp_a, emp_a2, emp_b])
        db.commit()

        db.add_all([
            DailyReport(
                emp_id=emp_a.id, schedule_date=DAY, schedule_type="正常",
                scheduled_start=time(9, 0), scheduled_end=time(18, 0),
                scheduled_hours=8.0, actual_hours=8.0, status="正常",
                late_minutes=0, early_minutes=0, overtime_hours=0,
            ),
            DailyReport(
                emp_id=emp_b.id, schedule_date=DAY, schedule_type="正常",
                scheduled_start=time(9, 0), scheduled_end=time(18, 0),
                scheduled_hours=8.0, actual_hours=8.0, status="正常",
                late_minutes=0, early_minutes=0, overtime_hours=0,
            ),
        ])
        schedule_a = Schedule(
            emp_id=emp_a.id, schedule_date=DAY, shift_name="行政班",
            time_segments=[], work_hours=8.0, schedule_type="正常",
        )
        schedule_b = Schedule(
            emp_id=emp_b.id, schedule_date=DAY, shift_name="行政班",
            time_segments=[], work_hours=8.0, schedule_type="正常",
        )
        db.add_all([schedule_a, schedule_b])
        db.add_all([
            Checkin(
                emp_no="HOT001", name="热线员工", dept=DEPT_A,
                checkin_time=datetime(2026, 11, 2, 9, 0),
                checkout_time=datetime(2026, 11, 2, 18, 0), import_batch="legacy",
            ),
            Checkin(
                emp_no="MKT001", name="市场部员工", dept=DEPT_B,
                checkin_time=datetime(2026, 11, 2, 9, 0),
                checkout_time=datetime(2026, 11, 2, 18, 0), import_batch="legacy",
            ),
        ])
        metrics = {
            "呼入人工服务-人工服务-通话次数": 10,
            "总体-工作总时长(秒)": 3600,
            "呼入人工服务-工单-生成总量": 2,
            "呼出服务-人工呼出呼叫量": 1,
            "操作次数及时长-示忙次数": 3,
            "操作次数及时长-示忙时长(秒)": 60,
            "操作次数及时长-休息次数": 2,
            "操作次数及时长-休息时长(秒)": 120,
        }
        db.add_all([
            Workload(
                date=DAY, account="HOT001", name="热线员工", emp_no="HOT001",
                team_desc=f"{DEPT_A}", metrics=metrics, import_batch="legacy",
            ),
            Workload(
                date=DAY, account="MKT001", name="市场部员工", emp_no="MKT001",
                team_desc=f"{DEPT_B}", metrics=metrics, import_batch="legacy",
            ),
        ])
        db.add_all([
            SeamlessOrder(
                order_no="ORDER-HOT", emp_no="HOT001", order_date=DAY,
                is_completed="是", is_excluded="否", is_duplicate="否",
                city="南宁", import_batch="legacy",
            ),
            SeamlessOrder(
                order_no="ORDER-MKT", emp_no="MKT001", order_date=DAY,
                is_completed="是", is_excluded="否", is_duplicate="否",
                city="南宁", import_batch="legacy",
            ),
        ])
        db.add_all([
            TrainingRecord(
                emp_no="HOT001", record_date=DAY, start_time="09:00",
                end_time="10:00", duration_minutes=60, type="培训",
            ),
            TrainingRecord(
                emp_no="MKT001", record_date=DAY, start_time="09:00",
                end_time="10:00", duration_minutes=60, type="培训",
            ),
        ])
        db.commit()

        global DEPT_TOKEN, ADMIN_TOKEN, EMP_B_ID, SCHEDULE_B_ID
        global CHECKIN_B_ID, WORKLOAD_B_ID, ORDER_B_ID, TRAINING_B_ID
        DEPT_TOKEN = create_access_token(data={"sub": str(dept_user.id)})
        ADMIN_TOKEN = create_access_token(data={"sub": str(admin.id)})
        EMP_B_ID = emp_b.id
        SCHEDULE_B_ID = schedule_b.id
        CHECKIN_B_ID = db.query(Checkin).filter(Checkin.emp_no == "MKT001").first().id
        WORKLOAD_B_ID = db.query(Workload).filter(Workload.account == "MKT001").first().id
        ORDER_B_ID = db.query(SeamlessOrder).filter(SeamlessOrder.order_no == "ORDER-MKT").first().id
        TRAINING_B_ID = db.query(TrainingRecord).filter(TrainingRecord.emp_no == "MKT001").first().id
    finally:
        db.close()
    yield


def test_dashboard_and_reports_are_hotline_only():
    headers = auth_header(DEPT_TOKEN)

    stats = client.get("/api/stats", params={"year_month": "2026-11"}, headers=headers)
    assert stats.status_code == 200
    data = stats.json()
    assert data["employee_count"] == 2
    assert data["monthly_total_days"] == 1
    assert data["latest_data_date"] == DAY.isoformat()

    trend = client.get("/api/daily-trend", params={"year_month": "2026-11"}, headers=headers)
    assert trend.status_code == 200
    day = next(item for item in trend.json() if item["date"] == DAY.isoformat())
    assert day["total"] == 1

    assert {item["team"] for item in client.get("/api/teams", headers=headers).json()} == {TEAM_A}
    assert {item["dept"] for item in client.get("/api/departments", headers=headers).json()} == {DEPT_A, DEPT_A2}
    assert {item["team"] for item in client.get("/api/team-hours", params={"year_month": "2026-11"}, headers=headers).json()} == {TEAM_A}

    daily = client.get("/api/reports/daily", params={"schedule_date": DAY.isoformat()}, headers=headers).json()
    assert daily["total"] == 1
    assert daily["items"][0]["emp_no"] == "HOT001"

    monthly = client.get("/api/reports/month-summary", params={"year_month": "2026-11"}, headers=headers).json()
    assert monthly["total"] == 2
    assert {item["emp_no"] for item in monthly["items"]} == {"HOT001", "HOT002"}

    ranking = client.get("/api/reports/team-ranking", params={"year_month": "2026-11"}, headers=headers).json()
    assert {item["team"] for item in ranking} == {TEAM_A}

    export = client.get(
        "/api/reports/dashboard-export", params={"year_month": "2026-11"}, headers=headers
    )
    assert export.status_code == 200
    text = export.content.decode("utf-8")
    assert TEAM_A in text
    assert TEAM_B not in text

    admin_stats = client.get(
        "/api/stats", params={"year_month": "2026-11"}, headers=auth_header(ADMIN_TOKEN)
    ).json()
    assert admin_stats["employee_count"] == 3
    assert admin_stats["monthly_total_days"] == 2


def test_checkins_and_schedules_reject_other_departments():
    headers = auth_header(DEPT_TOKEN)

    checkins = client.get("/api/checkins", headers=headers).json()
    assert checkins["total"] == 1
    assert checkins["items"][0]["emp_no"] == "HOT001"
    assert {item["dept"] for item in client.get("/api/checkins/departments", headers=headers).json()} == {DEPT_A}

    report = client.get("/api/checkins/report", params={"date": DAY.isoformat()}, headers=headers)
    assert report.status_code == 200
    assert {item["emp_no"] for item in report.json()["items"]} == {"HOT001"}

    personal = client.get(
        "/api/checkins/personal-report",
        params={"emp_no": "MKT001", "start_date": DAY.isoformat(), "end_date": DAY.isoformat()},
        headers=headers,
    )
    assert personal.status_code == 404

    schedules = client.get(
        "/api/schedules", params={"schedule_date": DAY.isoformat()}, headers=headers
    ).json()
    assert schedules["total"] == 1
    assert schedules["items"][0]["emp_no"] == "HOT001"

    update_other = client.put(
        f"/api/schedules/{SCHEDULE_B_ID}", json={"notes": "越权"}, headers=headers
    )
    assert update_other.status_code == 404
    delete_other = client.delete(f"/api/schedules/{SCHEDULE_B_ID}", headers=headers)
    assert delete_other.status_code == 404

    delete_checkin = client.delete(f"/api/checkins/{CHECKIN_B_ID}", headers=headers)
    assert delete_checkin.status_code == 404


def test_workload_broadband_and_training_are_hotline_only():
    headers = auth_header(DEPT_TOKEN)

    report = client.get(
        "/api/workloads/report",
        params={"start_date": DAY.isoformat(), "end_date": DAY.isoformat()},
        headers=headers,
    )
    assert report.status_code == 200
    items = report.json()["items"]
    assert [item["account"] for item in items] == ["HOT001"]

    production = client.get(
        "/api/workloads/daily-production",
        params={"year_month": "2026-11"},
        headers=headers,
    ).json()
    day = next(item for item in production if item["date"] == DAY.isoformat())
    assert day["people_count"] == 1
    assert day["call_count"] == 10

    team_prod = client.get(
        "/api/workloads/team-production", params={"year_month": "2026-11"}, headers=headers
    ).json()
    assert {item["team"] for item in team_prod} == {TEAM_A}

    export = client.get(
        "/api/workloads/report/export",
        params={"start_date": DAY.isoformat(), "end_date": DAY.isoformat()},
        headers=headers,
    )
    assert export.status_code == 200
    text = export.content.decode("utf-8")
    assert "HOT001" in text
    assert "MKT001" not in text

    orders = client.get("/api/broadband/orders", headers=headers).json()
    assert orders["total"] == 1
    assert orders["items"][0]["emp_no"] == "HOT001"
    broadband_report = client.get(
        "/api/broadband/report",
        params={"start_date": DAY.isoformat(), "end_date": DAY.isoformat()},
        headers=headers,
    ).json()
    assert {item["emp_no"] for item in broadband_report["items"]} == {"HOT001"}

    training = client.get("/api/training-records", headers=headers).json()
    assert training["total"] == 1
    assert training["items"][0]["emp_no"] == "HOT001"

    assert client.delete(f"/api/workloads/{WORKLOAD_B_ID}", headers=headers).status_code == 404
    assert client.delete(f"/api/broadband/orders/{ORDER_B_ID}", headers=headers).status_code == 404
    assert client.delete(f"/api/training-records/{TRAINING_B_ID}", headers=headers).status_code == 404


def test_employee_page_keeps_department_scope_and_supports_legacy_lookup():
    headers = auth_header(DEPT_TOKEN)

    legacy = client.get("/api/employees", params={"scope": "legacy"}, headers=headers).json()
    assert legacy["total"] == 2
    assert {item["emp_no"] for item in legacy["items"]} == {"HOT001", "HOT002"}

    dept = client.get("/api/employees", params={"scope": "dept"}, headers=headers).json()
    assert dept["total"] == 1
    assert dept["items"][0]["emp_no"] == "MKT001"

    legacy_teams = client.get(
        "/api/employees/teams", params={"scope": "legacy"}, headers=headers
    ).json()
    assert {item["team"] for item in legacy_teams} == {TEAM_A}

    admin_legacy = client.get(
        "/api/employees", params={"scope": "legacy"}, headers=auth_header(ADMIN_TOKEN)
    ).json()
    assert admin_legacy["total"] == 3


def test_legacy_import_only_needs_upload_permission_and_replaces_all_scope_data():
    headers = auth_header(DEPT_TOKEN)
    day2 = date(2026, 11, 3)

    db = TestingSessionLocal()
    try:
        db.add(Checkin(
            emp_no="HOT001", name="热线员工", dept=DEPT_A,
            checkin_time=datetime(2026, 11, 3, 9, 0),
            checkout_time=datetime(2026, 11, 3, 18, 0), import_batch="pre-import",
        ))
        db.commit()
    finally:
        db.close()

    csv_content = (
        "工号,姓名,签到时间,签退时间,设备号,归属部门\n"
        "MKT999,外部门员工,2026-11-03 09:00:00,2026-11-03 18:00:00,D999,其他部门"
    )
    resp = client.post(
        "/api/checkins/import",
        files={"file": ("checkins.csv", io.BytesIO(csv_content.encode("utf-8")), "text/csv")},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["count"] == 1

    db = TestingSessionLocal()
    try:
        records = db.query(Checkin).filter(
            Checkin.checkin_time >= datetime(2026, 11, 3),
            Checkin.checkin_time < datetime(2026, 11, 4),
        ).all()
        assert len(records) == 1
        assert records[0].emp_no == "MKT999"
        assert records[0].dept == "其他部门"
    finally:
        db.close()


def test_dept_user_leaders_follow_effective_dept_scope():
    db = TestingSessionLocal()
    db.add_all([
        Employee(
            emp_no="LHOTLDR",
            name="热线有效组长",
            dept=DEPT_B,
            team=TEAM_B,
            assign_dept=DEPT_A,
            assign_team=TEAM_A,
            role="组长",
            status="在职",
        ),
        Employee(
            emp_no="LMKTDR",
            name="市场部组长",
            dept=DEPT_B,
            team=TEAM_B,
            role="组长",
            status="在职",
        ),
    ])
    db.commit()
    try:
        headers = auth_header(DEPT_TOKEN)

        legacy_leaders = client.get(
            "/api/employees/leaders", params={"scope": "legacy"}, headers=headers
        )
        assert legacy_leaders.status_code == 200
        legacy_rows = legacy_leaders.json()
        assert {"dept": DEPT_A, "team": TEAM_A, "leader": "热线有效组长"} in legacy_rows
        assert all(item["dept"] != DEPT_B for item in legacy_rows)

        dept_leaders = client.get("/api/employees/leaders", headers=headers)
        assert dept_leaders.status_code == 200
        dept_rows = dept_leaders.json()
        assert {"dept": DEPT_B, "team": TEAM_B, "leader": "市场部组长"} in dept_rows
        assert all(item["leader"] != "热线有效组长" for item in dept_rows)

        workload = client.get(
            "/api/workloads/report",
            params={"start_date": DAY.isoformat(), "end_date": DAY.isoformat()},
            headers=headers,
        )
        assert workload.status_code == 200
        hot_workload = next(item for item in workload.json()["items"] if item["account"] == "HOT001")
        assert hot_workload["leader"] == "热线有效组长"

        checkins = client.get(
            "/api/checkins/report",
            params={"date": DAY.isoformat()},
            headers=headers,
        )
        assert checkins.status_code == 200
        hot_checkin = next(item for item in checkins.json()["items"] if item["emp_no"] == "HOT001")
        assert hot_checkin["leader"] == "热线有效组长"
    finally:
        db.query(Employee).filter(
            Employee.emp_no.in_(["LHOTLDR", "LMKTDR"])
        ).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_admin_reports_are_forced_to_effective_hotline_scope():
    db = TestingSessionLocal()
    emp_hot = Employee(
        emp_no="EFFHOT",
        name="有效热线组长",
        dept=DEPT_B,
        team=TEAM_B,
        assign_dept=DEPT_A,
        assign_team=TEAM_A,
        role="组长",
        status="在职",
    )
    emp_mkt = Employee(
        emp_no="EFFMKT",
        name="有效市场组长",
        dept=DEPT_A,
        team=TEAM_A,
        assign_dept=DEPT_B,
        assign_team=TEAM_B,
        role="组长",
        status="在职",
    )
    db.add_all([emp_hot, emp_mkt])
    db.commit()
    db.refresh(emp_hot)
    db.refresh(emp_mkt)
    try:
        db.add_all([
            Workload(
                date=DAY,
                account="EFFHOT",
                name="有效热线组长",
                emp_no="EFFHOT",
                team_desc=DEPT_B,
                metrics={},
                import_batch="effective-scope",
            ),
            Workload(
                date=DAY,
                account="EFFMKT",
                name="有效市场组长",
                emp_no="EFFMKT",
                team_desc=DEPT_A,
                metrics={},
                import_batch="effective-scope",
            ),
            Checkin(
                emp_no="EFFHOT",
                name="有效热线组长",
                dept=DEPT_B,
                checkin_time=datetime(2026, 11, 2, 9, 0),
                checkout_time=datetime(2026, 11, 2, 18, 0),
                import_batch="effective-scope",
            ),
            Checkin(
                emp_no="EFFMKT",
                name="有效市场组长",
                dept=DEPT_A,
                checkin_time=datetime(2026, 11, 2, 9, 0),
                checkout_time=datetime(2026, 11, 2, 18, 0),
                import_batch="effective-scope",
            ),
            DailyReport(
                emp_id=emp_hot.id,
                schedule_date=DAY,
                schedule_type="正常",
                scheduled_start=time(9, 0),
                scheduled_end=time(18, 0),
                scheduled_hours=8.0,
                actual_hours=8.0,
                status="正常",
                late_minutes=0,
                early_minutes=0,
                overtime_hours=0,
            ),
            DailyReport(
                emp_id=emp_mkt.id,
                schedule_date=DAY,
                schedule_type="正常",
                scheduled_start=time(9, 0),
                scheduled_end=time(18, 0),
                scheduled_hours=8.0,
                actual_hours=8.0,
                status="正常",
                late_minutes=0,
                early_minutes=0,
                overtime_hours=0,
            ),
            Schedule(
                emp_id=emp_hot.id,
                schedule_date=DAY,
                shift_name="行政班",
                time_segments=[],
                work_hours=8.0,
                schedule_type="正常",
            ),
            Schedule(
                emp_id=emp_mkt.id,
                schedule_date=DAY,
                shift_name="行政班",
                time_segments=[],
                work_hours=8.0,
                schedule_type="正常",
            ),
        ])
        db.commit()

        headers = auth_header(ADMIN_TOKEN)
        report_params = {"start_date": DAY.isoformat(), "end_date": DAY.isoformat()}

        workload = client.get("/api/workloads/report", params=report_params, headers=headers)
        assert workload.status_code == 200
        workload_items = workload.json()["items"]
        assert {item["account"] for item in workload_items} == {"HOT001", "EFFHOT"}
        assert next(item for item in workload_items if item["account"] == "HOT001")["leader"] == "有效热线组长"

        workload_export = client.get("/api/workloads/report/export", params=report_params, headers=headers)
        assert workload_export.status_code == 200
        workload_csv = workload_export.content.decode("utf-8")
        assert "HOT001" in workload_csv
        assert "EFFHOT" in workload_csv
        assert "MKT001" not in workload_csv
        assert "EFFMKT" not in workload_csv

        checkin_params = {"date": DAY.isoformat()}
        checkins = client.get("/api/checkins/report", params=checkin_params, headers=headers)
        assert checkins.status_code == 200
        checkin_items = checkins.json()["items"]
        assert {item["emp_no"] for item in checkin_items} == {"HOT001", "EFFHOT"}
        assert next(item for item in checkin_items if item["emp_no"] == "HOT001")["leader"] == "有效热线组长"

        checkin_export = client.get("/api/checkins/report/export", params=checkin_params, headers=headers)
        assert checkin_export.status_code == 200
        checkin_csv = checkin_export.content.decode("utf-8")
        assert "HOT001" in checkin_csv
        assert "EFFHOT" in checkin_csv
        assert "MKT001" not in checkin_csv
        assert "EFFMKT" not in checkin_csv

        team_report = client.get("/api/checkins/team-report", params=checkin_params, headers=headers)
        assert team_report.status_code == 200
        assert {item["emp_no"] for item in team_report.json()["items"]} == {"HOT001", "EFFHOT"}

        time_analysis = client.get("/api/checkins/time-analysis", params=checkin_params, headers=headers)
        assert time_analysis.status_code == 200
        hour_nine = next(item for item in time_analysis.json()["hourly"] if item["hour"] == 9)
        assert hour_nine["checkin_count"] == 2
        assert {item["team"] for item in hour_nine["checkin_teams"]} == {TEAM_A}

        hour_persons = client.get(
            "/api/checkins/time-analysis/persons",
            params={**checkin_params, "hour": 9, "type": "checkin"},
            headers=headers,
        )
        assert hour_persons.status_code == 200
        assert {item["emp_no"] for item in hour_persons.json()["items"]} == {"HOT001", "EFFHOT"}

        shift_persons = client.get(
            "/api/checkins/time-analysis/persons",
            params={**checkin_params, "shift": "早班"},
            headers=headers,
        )
        assert shift_persons.status_code == 200
        assert {item["emp_no"] for item in shift_persons.json()["items"]} == {"HOT001", "EFFHOT"}

        personal_params = {
            "start_date": DAY.isoformat(),
            "end_date": DAY.isoformat(),
        }
        assert client.get(
            "/api/checkins/personal-report",
            params={**personal_params, "emp_no": "HOT001"},
            headers=headers,
        ).status_code == 200
        assert client.get(
            "/api/checkins/personal-report",
            params={**personal_params, "emp_no": "EFFHOT"},
            headers=headers,
        ).status_code == 200
        assert client.get(
            "/api/checkins/personal-report",
            params={**personal_params, "emp_no": "MKT001"},
            headers=headers,
        ).status_code == 404
        assert client.get(
            "/api/checkins/personal-report",
            params={**personal_params, "emp_no": "EFFMKT"},
            headers=headers,
        ).status_code == 404

        hotline_teams = client.get(
            "/api/employees/teams",
            params={"include_dept": True, "scope": "hotline"},
            headers=headers,
        )
        assert hotline_teams.status_code == 200
        assert {item["team"] for item in hotline_teams.json()} == {TEAM_A}
        assert all(item["dept"].startswith(HOTLINE) for item in hotline_teams.json())

        hotline_leaders = client.get(
            "/api/employees/leaders",
            params={"scope": "hotline"},
            headers=headers,
        )
        assert hotline_leaders.status_code == 200
        assert {"dept": DEPT_A, "team": TEAM_A, "leader": "有效热线组长"} in hotline_leaders.json()
        assert all(item["leader"] != "有效市场组长" for item in hotline_leaders.json())
    finally:
        db.rollback()
        db.query(Checkin).filter(Checkin.emp_no.in_(["EFFHOT", "EFFMKT"])).delete(synchronize_session=False)
        db.query(Workload).filter(Workload.account.in_(["EFFHOT", "EFFMKT"])).delete(synchronize_session=False)
        db.query(DailyReport).filter(DailyReport.emp_id.in_([emp_hot.id, emp_mkt.id])).delete(synchronize_session=False)
        db.query(Schedule).filter(Schedule.emp_id.in_([emp_hot.id, emp_mkt.id])).delete(synchronize_session=False)
        db.query(Employee).filter(Employee.emp_no.in_(["EFFHOT", "EFFMKT"])).delete(synchronize_session=False)
        db.commit()
        db.close()
