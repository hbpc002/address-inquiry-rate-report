import io
import os
import sys
from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("DATABASE_URL", "postgresql://postgres:admin123%40kf@localhost:5432/schedule_test")

from fastapi.testclient import TestClient

import app.models  # noqa: F401
from app.api.cross_marketing import TARGETS_KEY, _parse_workbook
from app.core.security import get_current_user
from app.main import app
from app.models.app_config import AppConfig
from app.models.cross_marketing_daily import CrossMarketingDaily
from app.models.database import Base, SessionLocal, engine, init_db

ADMIN = {"id": 1, "username": "cross_admin", "role": "admin", "is_system": True, "permissions": "{}"}

client = TestClient(app)
_previous_override = None


def setup_module():
    global _previous_override
    Base.metadata.drop_all(bind=engine)
    init_db()
    _previous_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: ADMIN


def teardown_module():
    global _previous_override
    if _previous_override is not None:
        app.dependency_overrides[get_current_user] = _previous_override
    else:
        app.dependency_overrides.pop(get_current_user, None)
    _previous_override = None


@pytest.fixture(autouse=True)
def _clean_cross_marketing_data():
    db = SessionLocal()
    try:
        db.query(CrossMarketingDaily).delete()
        db.query(AppConfig).filter(AppConfig.key == TARGETS_KEY).delete()
        db.commit()
    finally:
        db.close()


def _workbook_bytes(report_date, values, total_city="合计", total_channel="合计"):
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "日期"
    ws["B1"] = datetime.combine(report_date, datetime.min.time())
    ws["A2"] = "交叉营销日报（2026版）"
    ws["A3"] = "统计日期"
    ws["B3"] = "通报省份名称"
    ws["C3"] = "地市名称"
    ws["D3"] = "受理渠道"
    ws.merge_cells("E3:J3")
    ws["E3"] = "客服发展量合计"
    ws.merge_cells("K3:M3")
    ws["K3"] = "通报指标"
    ws.merge_cells("K4:M4")
    ws["K4"] = "用户量"
    for col, label in enumerate(
        ["叠加包", "套餐变更", "宽带新装", "移网新装", "终端", "云智产品"],
        start=5,
    ):
        ws.cell(5, col, label)
    ws["K5"] = "小计"
    ws["L5"] = "来话"
    ws["M5"] = "去话"

    ws["A6"] = report_date
    ws["B6"] = "广西"
    ws["C6"] = "南宁"
    ws["D6"] = "合计"
    for col in range(5, 11):
        ws.cell(6, col, 999)
    ws["L6"] = 999

    ws["A7"] = report_date
    ws["B7"] = "广西"
    ws["C7"] = total_city
    ws["D7"] = total_channel
    for col, value in zip(range(5, 11), values[:6]):
        ws.cell(7, col, value)
    ws["K7"] = 0
    ws["L7"] = values[6]
    ws["M7"] = 0

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _import(report_date, values, filename=None):
    content = _workbook_bytes(report_date, values)
    return client.post(
        "/api/cross-marketing/import",
        files={
            "file": (
                filename or f"交叉营销日报-{report_date.isoformat()}.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )


def test_parse_sample_files_when_present():
    sample_dir = ROOT / "test_file"
    files = sorted(sample_dir.glob("交叉营销日报*2026121*.XLSX"))
    if len(files) < 2:
        pytest.skip("样例文件不存在")

    first = _parse_workbook(files[0].read_bytes())
    second = _parse_workbook(files[1].read_bytes())
    assert first["report_date"] == date(2026, 12, 11)
    assert first["business_volume"] == 24254
    assert first["user_count"] == 280191
    assert second["report_date"] == date(2026, 12, 12)
    assert second["business_volume"] == 26948
    assert second["user_count"] == 300096
    assert second["online_direct"] == 20231
    assert second["cloud_product"] == 847


def test_sample_files_import_and_report_when_present():
    files = sorted((ROOT / "test_file").glob("交叉营销日报*2026121*.XLSX"))
    if len(files) < 2:
        pytest.skip("样例文件不存在")
    for path in files:
        response = client.post(
            "/api/cross-marketing/import",
            files={
                "file": (
                    path.name,
                    path.read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert response.status_code == 200, response.text

    data = client.get("/api/cross-marketing/report", params={"year_month": "2026-12"}).json()
    day = next(row for row in data["days"] if row["date"] == "2026-12-12")
    assert day["business_volume"] == 2694
    assert day["user_count"] == 19905
    assert data["total"]["business_volume"] == 26948
    assert data["total"]["user_count"] == 300096
    assert data["total"]["completion"] == 59.04
    assert data["missing_previous_dates"] == ["2026-12-11"]


def test_import_and_report_daily_increment():
    first = _import(date(2026, 3, 1), (10, 2, 3, 1, 4, 5, 100))
    assert first.status_code == 200, first.text
    assert first.json()["overwritten"] is False

    second = _import(date(2026, 3, 2), (20, 4, 6, 2, 8, 10, 160))
    assert second.status_code == 200, second.text
    assert second.json()["overwritten"] is False

    report = client.get("/api/cross-marketing/report", params={"year_month": "2026-03"})
    assert report.status_code == 200, report.text
    data = report.json()
    assert len(data["days"]) == 31
    assert data["record_count"] == 2
    assert data["missing_previous_dates"] == []
    assert data["days"][0]["business_volume"] == 25
    assert data["days"][0]["user_count"] == 100
    assert data["days"][0]["completion"] == 0.76
    assert data["days"][1]["business_volume"] == 25
    assert data["days"][1]["user_count"] == 60
    assert data["days"][1]["completion"] == 0.76
    assert data["total"]["business_volume"] == 50
    assert data["total"]["user_count"] == 160
    assert data["total"]["completion"] == 205.46


def test_reimport_same_date_overwrites():
    assert _import(date(2026, 3, 1), (10, 2, 3, 1, 4, 5, 100)).status_code == 200
    response = _import(date(2026, 3, 1), (11, 2, 3, 1, 4, 5, 101))
    assert response.status_code == 200, response.text
    assert response.json()["overwritten"] is True

    db = SessionLocal()
    try:
        assert db.query(CrossMarketingDaily).count() == 1
    finally:
        db.close()


def test_missing_previous_day_is_not_treated_as_daily_value():
    assert _import(date(2026, 3, 3), (30, 6, 9, 3, 12, 15, 230)).status_code == 200
    report = client.get("/api/cross-marketing/report", params={"year_month": "2026-03"})
    data = report.json()
    day = next(row for row in data["days"] if row["date"] == "2026-03-03")
    assert day["business_volume"] is None
    assert day["completion"] is None
    assert data["missing_previous_dates"] == ["2026-03-03"]
    assert data["total"]["business_volume"] == 75


def test_targets_can_be_read_and_updated():
    response = client.get("/api/cross-marketing/targets")
    assert response.status_code == 200, response.text
    assert response.json() == {"daily_target": 3287, "conversion_rate": 15.21}

    updated = client.put(
        "/api/cross-marketing/targets",
        json={"daily_target": 4000, "conversion_rate": 12.5},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json() == {"daily_target": 4000, "conversion_rate": 12.5}
    assert client.get("/api/cross-marketing/targets").json() == {
        "daily_target": 4000,
        "conversion_rate": 12.5,
    }


def test_total_completion_empty_when_user_count_or_rate_is_zero():
    assert _import(date(2026, 4, 1), (10, 2, 3, 1, 4, 5, 0)).status_code == 200
    data = client.get("/api/cross-marketing/report", params={"year_month": "2026-04"}).json()
    assert data["total"]["completion"] is None

    assert _import(date(2026, 4, 2), (20, 4, 6, 2, 8, 10, 100)).status_code == 200
    updated = client.put(
        "/api/cross-marketing/targets",
        json={"daily_target": 3287, "conversion_rate": 0},
    )
    assert updated.status_code == 200, updated.text
    data = client.get("/api/cross-marketing/report", params={"year_month": "2026-04"}).json()
    assert data["total"]["completion"] is None


def test_report_export_contains_daily_and_total():
    assert _import(date(2026, 3, 1), (10, 2, 3, 1, 4, 5, 100)).status_code == 200
    response = client.get("/api/cross-marketing/report/export", params={"year_month": "2026-03"})
    assert response.status_code == 200, response.text
    text = response.content.decode("utf-8-sig")
    assert "2026-03-01" in text
    assert "合计" in text
    assert "0.76%" in text
    assert "164.37%" in text
