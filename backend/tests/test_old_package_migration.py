import csv
import io
import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault(
    "DATABASE_URL", "postgresql://postgres:admin123%40kf@localhost:5432/schedule_test"
)

import app.models  # noqa: F401
from app.core.security import get_current_user, get_password_hash
from app.main import app
from app.models.database import Base, SessionLocal, engine, init_db
from app.models.employee import Employee
from app.models.old_package_migration import OldPackageMigrationRecord
from app.models.operation_log import OperationLog
from app.models.user import User

ADMIN = {"id": 1, "username": "migration_admin", "role": "admin", "is_system": True, "permissions": "{}"}
client = TestClient(app)
_prev_override = None


def _override_user():
    return ADMIN


def setup_module():
    global _prev_override
    Base.metadata.drop_all(bind=engine)
    init_db()
    _prev_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = _override_user
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.id == 1).first():
            db.add(
                User(
                    id=1,
                    username="migration_admin",
                    password_hash=get_password_hash("x"),
                    role="admin",
                    is_active=True,
                )
            )
            db.commit()
    finally:
        db.close()


def teardown_module():
    global _prev_override
    if _prev_override is not None:
        app.dependency_overrides[get_current_user] = _prev_override
    else:
        app.dependency_overrides.pop(get_current_user, None)
    _prev_override = None


def _clean():
    db = SessionLocal()
    try:
        db.query(OldPackageMigrationRecord).delete()
        db.query(Employee).delete()
        db.query(OperationLog).delete()
        db.commit()
    finally:
        db.close()


def _seed_employees():
    db = SessionLocal()
    try:
        db.add_all(
            [
                Employee(emp_no="KF001", name="张三", team="热线1组", dept="客服部", status="在职"),
                Employee(emp_no="KF002", name="李四", team="热线2组", dept="客服部", status="在职"),
                Employee(emp_no="KF009", name="赵组长", team="热线1组", dept="客服部", role="组长", status="在职"),
            ]
        )
        db.commit()
    finally:
        db.close()


EN_HEADERS = [
    "CONTACT_ID",
    "MONTH_ID",
    "DAY_ID",
    "CODE_CONTACT_DIRECTION",
    "USER_CODE",
    "CREATE_NAME",
    "SERVICE_NO",
    "hit_user_info",
    "hit_old_product",
    "hit_xs",
    "old_product_id",
    "old_product_name",
    "new_product_id",
    "new_product_name",
]

CN_HEADERS = [
    "接触ID",
    "月份",
    "日期（日）",
    "呼入呼出标识",
    "客服工号",
    "员工姓名",
    "业务号码",
    "宽表命中标记",
    "旧产品命中标记",
    "直办表命中标记",
    "旧产品ID",
    "旧产品名称",
    "新产品ID",
    "新产品名称",
]


def _row(
    contact="C1",
    month="202611",
    day="02",
    direction="01",
    user="KF001",
    name="张三",
    service="13800000001",
    hit_user=1,
    hit_old=1,
    hit_xs=1,
    old_id="OLD1",
    old_name="旧套餐A",
    new_id="NEW1",
    new_name="新套餐B",
):
    return [
        contact,
        month,
        day,
        direction,
        user,
        name,
        service,
        str(hit_user),
        str(hit_old),
        str(hit_xs),
        old_id,
        old_name,
        new_id,
        new_name,
    ]


def _csv_bytes(rows, headers=None):
    headers = headers or EN_HEADERS
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def _post_csv(rows, headers=None, force=False, filename="old_package.csv"):
    return client.post(
        "/api/old-package-migrations/import",
        files={"file": (filename, _csv_bytes(rows, headers), "text/csv")},
        data={"force": "true" if force else "false"},
    )


class TestOldPackageMigration:
    def setup_method(self):
        _clean()
        _seed_employees()

    def test_import_and_multi_dimension_report_with_team_leader(self):
        rows = [
            _row("C1", day="02", direction="01", user="KF001", hit_user=1, hit_old=1, hit_xs=1),
            _row("C2", day="02", direction="02", user="KF001", hit_user=1, hit_old=0, hit_xs=0, old_id="", old_name="", new_id="", new_name=""),
            _row("C3", day="03", direction="03", user="KF002", name="李四", hit_user=1, hit_old=1, hit_xs=0, new_id="", new_name=""),
            _row("C4", day="03", direction="04", user="KF003", name="未匹配", hit_user=0, hit_old=0, hit_xs=1, old_id="", old_name=""),
        ]
        resp = _post_csv(rows)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["count"] == 4
        assert body["dates"] == ["2026-11-02", "2026-11-03"]
        assert body["source"] == "旧套餐迁转CSV"

        listing = client.get("/api/old-package-migrations").json()
        assert listing["total"] == 4
        first = next(item for item in listing["items"] if item["contact_id"] == "C1")
        assert first["record_date"] == "2026-11-02"
        assert first["code_contact_direction"] == "呼入"
        assert first["hit_user_info"] == 1
        assert first["team"] == "热线1组"
        assert first["leader"] == "赵组长"

        report = client.get(
            "/api/old-package-migrations/report", params={"year_month": "2026-11"}
        ).json()
        stats = report["stats"]
        assert stats["contact_count"] == 4
        assert stats["hit_old_product_count"] == 2
        assert stats["migration_count"] == 1
        assert stats["call_in_count"] == 2
        assert stats["call_out_count"] == 2
        assert stats["hit_old_product_rate"] == 0.5
        assert stats["migration_rate"] == 0.25
        assert stats["people_count"] == 3
        for removed in (
            "hit_user_info_count",
            "hit_user_info_rate",
            "hit_xs_count",
            "hit_xs_rate",
        ):
            assert removed not in stats
        assert "employees" not in report

        team = next(item for item in report["teams"] if item["team"] == "热线1组")
        assert team["leader"] == "赵组长"
        assert team["people"] == 1
        assert team["contact_count"] == 2
        assert team["migration_count"] == 1

        klass = next(item for item in report["classes"] if item["class_name"] == "热线")
        assert klass["contact_count"] == 3

        assert report["days"][0]["date"] == "2026-11-02"
        assert report["days"][0]["contact_count"] == 2
        assert report["days"][1]["date"] == "2026-11-03"

        direction = next(item for item in report["directions"] if item["direction"] == "呼入失败")
        assert direction["contact_count"] == 1
        old_product = next(item for item in report["old_products"] if item["old_product_name"] == "旧套餐A")
        assert old_product["contact_count"] == 2
        new_product = next(item for item in report["new_products"] if item["new_product_name"] == "新套餐B")
        assert new_product["contact_count"] == 2

        team_export = client.get(
            "/api/old-package-migrations/report/export",
            params={"year_month": "2026-11", "dimension": "team"},
        )
        assert team_export.status_code == 200
        text = team_export.content.decode("utf-8-sig")
        assert "组长" in text
        assert "赵组长" in text
        assert "50.00%" in text
        assert "用户标签表命中" not in text
        assert "直办命中" not in text
        assert "客服工号" not in text

        default_export = client.get(
            "/api/old-package-migrations/report/export",
            params={"year_month": "2026-11"},
        )
        assert default_export.status_code == 200
        default_text = default_export.content.decode("utf-8-sig")
        assert default_text.splitlines()[0].startswith("部门组,部门,班组,组长,人数")
        assert "客服工号" not in default_text

        invalid_export = client.get(
            "/api/old-package-migrations/report/export",
            params={"year_month": "2026-11", "dimension": "employee"},
        )
        assert invalid_export.status_code == 400

        detail_export = client.get(
            "/api/old-package-migrations/report/details/export",
            params={"year_month": "2026-11"},
        )
        assert detail_export.status_code == 200
        assert "C1" in detail_export.content.decode("utf-8-sig")

    def test_report_filters_and_details(self):
        rows = [
            _row("C1", day="02", direction="01", user="KF001", hit_old=1, hit_xs=1),
            _row("C2", day="02", direction="02", user="KF001", hit_old=0, hit_xs=0, old_id="", old_name="", new_id="", new_name=""),
            _row("C3", day="03", direction="01", user="KF002", name="李四", hit_old=1, hit_xs=0, new_id="", new_name=""),
        ]
        assert _post_csv(rows).status_code == 200

        by_team = client.get(
            "/api/old-package-migrations/report",
            params={"year_month": "2026-11", "team": "热线1组"},
        ).json()
        assert by_team["stats"]["contact_count"] == 2
        assert "employees" not in by_team
        assert [item["team"] for item in by_team["teams"]] == ["热线1组"]
        assert set(by_team["options"]["teams"]) == {"热线1组", "热线2组"}

        by_direction = client.get(
            "/api/old-package-migrations/report",
            params={"year_month": "2026-11", "direction": "呼入"},
        ).json()
        assert by_direction["stats"]["contact_count"] == 2
        assert by_direction["stats"]["migration_count"] == 1

        by_product = client.get(
            "/api/old-package-migrations/report",
            params={"year_month": "2026-11", "old_product_name": "旧套餐A"},
        ).json()
        assert by_product["stats"]["contact_count"] == 2

        details = client.get(
            "/api/old-package-migrations/report/details",
            params={"year_month": "2026-11", "page": 1, "limit": 2},
        ).json()
        assert details["total"] == 3
        assert len(details["items"]) == 2

    def test_csv_dedup_same_date_update_and_overwrite_confirm(self):
        dup = _post_csv(
            [
                _row("C1", hit_old=0, hit_xs=0),
                _row("C1", hit_old=1, hit_xs=1),
            ]
        )
        assert dup.status_code == 200, dup.text
        assert dup.json()["count"] == 1
        assert dup.json()["skipped"] == 1
        report = client.get(
            "/api/old-package-migrations/report", params={"year_month": "2026-11"}
        ).json()
        assert report["stats"]["contact_count"] == 1
        assert report["stats"]["migration_count"] == 1

        same_day = _post_csv([_row("C1", direction="02", hit_old=1, hit_xs=0)])
        assert same_day.status_code == 200, same_day.text
        listing = client.get("/api/old-package-migrations").json()
        assert listing["total"] == 1
        assert listing["items"][0]["code_contact_direction"] == "呼出"
        assert listing["items"][0]["hit_xs"] == 0

        assert _post_csv([_row("C2"), _row("C3")]).status_code == 200
        partial = _post_csv([_row("C9")])
        assert partial.status_code == 409, partial.text
        conflict = partial.json()["detail"]
        assert conflict["code"] == "import_overwrite_confirm"
        assert conflict["conflicts"] == [{"date": "2026-11-02", "existing": 2, "incoming": 1}]
        assert client.get("/api/old-package-migrations").json()["total"] == 2

        forced = _post_csv([_row("C9")], force=True)
        assert forced.status_code == 200, forced.text
        listing = client.get("/api/old-package-migrations").json()
        assert listing["total"] == 1
        assert listing["items"][0]["contact_id"] == "C9"

    def test_chinese_headers_and_invalid_csv(self):
        rows = [_row("Z1", direction="03", user="KF002", name="李四")]
        resp = _post_csv(rows, headers=CN_HEADERS, filename="cn.csv")
        assert resp.status_code == 200, resp.text
        item = client.get("/api/old-package-migrations").json()["items"][0]
        assert item["contact_id"] == "Z1"
        assert item["code_contact_direction"] == "呼出失败"
        assert item["record_date"] == "2026-11-02"

        bad = client.post(
            "/api/old-package-migrations/import",
            files={"file": ("bad.csv", "name,value\nA,1\n".encode("utf-8"), "text/csv")},
        )
        assert bad.status_code == 400
        assert "CSV表头" in bad.json()["detail"]

    def test_delete_by_date_batch_and_single(self):
        first = _post_csv([_row("D1")])
        batch = first.json()["batch"]
        deleted = client.delete("/api/old-package-migrations/by-date", params={"date": "2026-11-02"})
        assert deleted.status_code == 200
        assert deleted.json()["count"] == 1

        second = _post_csv([_row("D2")])
        batch = second.json()["batch"]
        deleted = client.delete(f"/api/old-package-migrations/import/{batch}")
        assert deleted.status_code == 200
        assert deleted.json()["count"] == 1

        assert _post_csv([_row("D3")]).status_code == 200
        record_id = client.get("/api/old-package-migrations").json()["items"][0]["id"]
        deleted = client.delete(f"/api/old-package-migrations/{record_id}")
        assert deleted.status_code == 200

    def test_department_scope_and_permissions(self):
        dept_a = "广西分公司>>省中心>>客户服务营销中心>>热线运营组>>A部门"
        dept_b = "广西分公司>>省中心>>客户服务营销中心>>热线运营组>>B部门"
        db = SessionLocal()
        try:
            db.query(Employee).filter(Employee.emp_no == "KF001").update({"dept": dept_a})
            db.query(Employee).filter(Employee.emp_no == "KF002").update({"dept": dept_b})
            db.commit()
        finally:
            db.close()

        resp = _post_csv([_row("S1", user="KF001"), _row("S2", user="KF002", name="李四")])
        assert resp.status_code == 200, resp.text

        original = app.dependency_overrides.get(get_current_user)
        app.dependency_overrides[get_current_user] = lambda: {
            "id": 2,
            "username": "dept_user",
            "role": "user",
            "is_system": False,
            "permissions": json.dumps(
                {
                    "old_package_migration.view": True,
                    "old_package_migration_report.view": True,
                }
            ),
            "data_scope": "dept",
            "department_group_paths": [dept_a],
        }
        try:
            listing = client.get("/api/old-package-migrations").json()
            assert listing["total"] == 1
            assert listing["items"][0]["user_code"] == "KF001"

            report = client.get(
                "/api/old-package-migrations/report", params={"year_month": "2026-11"}
            ).json()
            assert "employees" not in report
            assert [item["team"] for item in report["teams"]] == ["热线1组"]
            assert report["stats"]["contact_count"] == 1
            assert report["stats"]["migration_count"] == 1

            denied = client.post(
                "/api/old-package-migrations/import",
                files={"file": ("denied.csv", _csv_bytes([_row("S3")]), "text/csv")},
            )
            assert denied.status_code == 403
            denied_delete = client.delete(
                "/api/old-package-migrations/by-date", params={"date": "2026-11-02"}
            )
            assert denied_delete.status_code == 403
        finally:
            if original is not None:
                app.dependency_overrides[get_current_user] = original
            else:
                app.dependency_overrides.pop(get_current_user, None)
