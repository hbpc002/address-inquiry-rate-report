import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault('DATABASE_URL', 'postgresql://postgres:admin123%40kf@localhost:5432/schedule_test')

from fastapi.testclient import TestClient
from app.models.database import Base, engine, SessionLocal, init_db
from app.models.seamless_order import SeamlessOrder
from app.models.employee import Employee
from app.models.salary_config import SalaryConfig
from app.main import app
from app.core.security import get_current_user
from sqlalchemy import text
from datetime import date
import csv
import io


_admin_user = {
    "id": 1,
    "username": "admin",
    "role": "admin",
    "is_system": True,
    "permissions": "{}",
}


def override_get_current_user():
    return _admin_user


app.dependency_overrides[get_current_user] = override_get_current_user
client = TestClient(app)


def setup_module():
    app.dependency_overrides[get_current_user] = override_get_current_user
    Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    try:
        db.execute(text("INSERT INTO users (id, username, password_hash, role, is_active) VALUES (1, 'test_admin', 'x', 'admin', true)"))
        db.commit()
    finally:
        db.close()


def teardown_module():
    app.dependency_overrides.clear()


def _clean_tables(db):
    for table in ["seamless_orders", "employees"]:
        db.execute(text(f"DELETE FROM {table}"))
    db.commit()


def _create_test_employees(db):
    employees_data = [
        ("KF770001", "张三", "云网一组"),
        ("KF770002", "李四", "云网二组"),
        ("KF770003", "王五", "云网一组"),
        ("KF770004", "赵六", "宽带一组"),
        ("KF770005", "离职员工", "宽带一组"),
    ]
    for emp_no, name, team in employees_data:
        existing = db.query(Employee).filter(Employee.emp_no == emp_no).first()
        if not existing:
            status = "离职" if emp_no == "KF770005" else "在职"
            db.add(Employee(emp_no=emp_no, name=name, team=team, dept="宽带营销中心", status=status))
    db.commit()


def _make_xlsx(rows: list[list]) -> io.BytesIO:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet_0"

    ws.append(["新客服无缝订单统计表"])
    ws.append(["导出日期", "2026-06-30"])

    header = [
        "新客服无缝订单号", "下单新客服工号", "下单日期", "是否竣工", "地市名称",
        "是否1小时短单", "是否剔除", "是否重复单", "线下办理CB订单号",
        "线下办理CB业务号码", "线下办理CB订单状态", "最终办理产品名称",
        "最终办理宽带速率", "线下办理CB竣工时间", "订单状态", "月份",
        "中台意向单受理人工号",
    ]
    # 第3行(索引2)为表头
    ws.append(header)

    for row in rows:
        padded = list(row) + [""] * (len(header) - len(row))
        ws.append(padded)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _upload_xlsx(xlsx_bytes: io.BytesIO, filename="broadband.xlsx"):
    data = {"file": (filename, xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    return client.post("/api/broadband/orders/import", files=data)


_CSV_HEADER = [
    "新客服无缝订单号", "下单新客服工号", "下单日期", "是否竣工", "地市名称",
    "是否1小时短单", "是否剔除", "是否重复单", "线下办理CB订单号",
    "线下办理CB业务号码", "线下办理CB订单状态", "最终办理产品名称",
    "最终办理宽带速率", "线下办理CB竣工时间", "订单状态", "CB竣工时间",
    "订单所在月份", "中台意向单受理人工号", "分区dd", "变更标识",
]


def _csv_row(order_no="OD0001", emp_no="KF770001", order_date="2026/12/1",
             completed="是", city="南宁", hour_short="否", excluded="否",
             duplicate="否", cb_order_no="CB001", cb_business_no="18800000000",
             cb_order_status="完工", product="300M", speed="300",
             finish_time="2026/12/1 10:00", order_status="竣工",
             cb_finish_time=None, month="202612", intention="KF880001",
             partition="24", change_flag=""):
    if cb_finish_time is None:
        cb_finish_time = finish_time if order_status == "竣工" else ""
    values = {
        "新客服无缝订单号": order_no,
        "下单新客服工号": emp_no,
        "下单日期": order_date,
        "是否竣工": completed,
        "地市名称": city,
        "是否1小时短单": hour_short,
        "是否剔除": excluded,
        "是否重复单": duplicate,
        "线下办理CB订单号": cb_order_no,
        "线下办理CB业务号码": cb_business_no,
        "线下办理CB订单状态": cb_order_status,
        "最终办理产品名称": product,
        "最终办理宽带速率": speed,
        "线下办理CB竣工时间": finish_time,
        "订单状态": order_status,
        "CB竣工时间": cb_finish_time,
        "订单所在月份": month,
        "中台意向单受理人工号": intention,
        "分区dd": partition,
        "变更标识": change_flag,
    }
    return [values.get(col, "") for col in _CSV_HEADER]


def _make_csv(rows, encoding="gbk"):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(_CSV_HEADER)
    writer.writerows(rows)
    return io.BytesIO(output.getvalue().encode(encoding))


def _upload_csv(csv_bytes: io.BytesIO, filename="new_source.csv"):
    data = {"file": (filename, csv_bytes, "text/csv")}
    return client.post("/api/broadband/orders/import", files=data)


def _base_row(order_no="OD0001", emp_no="KF770001", order_date="2026-06-28",
              completed="是", city="南宁", hour_short="否", excluded="否",
              duplicate="否", product="300M", intention="KF880001",
              finish_time="2026-06-28 10:00:00", extra=""):
    row = [order_no, emp_no, order_date, completed, city, hour_short, excluded,
           duplicate, "CB001", "18800000000", "已竣工", product, "300M",
           finish_time, "竣工", "2026-06", intention]
    if extra:
        row.append(extra)
    return row


class TestBroadbandImport:

    def setup_method(self):
        db = SessionLocal()
        try:
            _clean_tables(db)
        finally:
            db.close()

    def test_import_normal(self):
        rows = [_base_row(), _base_row("OD0002", "KF770002")]
        resp = _upload_xlsx(_make_xlsx(rows))
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2
        assert len(data["batch"]) == 8

    def test_dept_scope_with_upload_permission_can_import(self):
        from app.core.security import get_current_user

        original = app.dependency_overrides.get(get_current_user)
        app.dependency_overrides[get_current_user] = lambda: {
            "id": 1,
            "username": "dept_upload_user",
            "role": "user",
            "is_system": False,
            "permissions": '{"broadband.upload": true}',
            "data_scope": "dept",
            "department_group_paths": ["其他部门"],
        }
        try:
            resp = _upload_xlsx(_make_xlsx([_base_row("OD0009", "KF999999")]))
            assert resp.status_code == 200, resp.text
            assert resp.json()["count"] == 1
        finally:
            if original is not None:
                app.dependency_overrides[get_current_user] = original
            else:
                app.dependency_overrides.pop(get_current_user, None)

    def test_import_dedupes_by_order_no(self):
        rows = [_base_row("OD0001"), _base_row("OD0001")]
        resp = _upload_xlsx(_make_xlsx(rows))
        assert resp.status_code == 200
        assert resp.json()["count"] == 1

    def test_import_replaces_old_records_on_same_date(self):
        rows1 = [_base_row("OD0001")]
        resp1 = _upload_xlsx(_make_xlsx(rows1))
        assert resp1.status_code == 200
        assert resp1.json()["count"] == 1

        rows2 = [_base_row("OD0002", product="1000M")]
        resp2 = _upload_xlsx(_make_xlsx(rows2))
        assert resp2.status_code == 200
        assert resp2.json()["count"] == 1

        db = SessionLocal()
        try:
            records = db.query(SeamlessOrder).all()
            assert len(records) == 1
            assert records[0].order_no == "OD0002"
        finally:
            db.close()

    def test_import_skips_bad_date(self):
        rows = [_base_row(order_date="not-a-date")]
        resp = _upload_xlsx(_make_xlsx(rows))
        assert resp.status_code == 400

    def test_import_skips_missing_order_no(self):
        rows = [_base_row(order_no="")]
        resp = _upload_xlsx(_make_xlsx(rows))
        assert resp.status_code == 400

    def test_import_parses_finish_date(self):
        rows = [
            _base_row("OD0001", finish_time="2026-06-28 10:00:00"),
            _base_row("OD0002", finish_time="--"),
        ]
        resp = _upload_xlsx(_make_xlsx(rows))
        assert resp.status_code == 200

        db = SessionLocal()
        try:
            records = {r.order_no: r for r in db.query(SeamlessOrder).all()}
            assert records["OD0001"].finish_date == date(2026, 6, 28)
            assert records["OD0002"].finish_date is None
        finally:
            db.close()

    def test_import_invalid_file(self):
        data = {"file": ("empty.xlsx", io.BytesIO(b"not an excel"),
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
        resp = client.post("/api/broadband/orders/import", files=data)
        assert resp.status_code == 400

    def test_import_new_csv_source(self):
        rows = [_csv_row(
            order_no="2612010863084632\t",
            order_date="2026/12/1",
            finish_time="2026/12/7 12:43",
            product="全国一家亲异地宽带300M产品",
            speed="300",
            month="202612",
            cb_order_no="5926120786437297\t",
        )]
        resp = _upload_csv(_make_csv(rows), filename="seamless_orders_raw.xlsx")
        assert resp.status_code == 200, resp.text
        assert resp.json()["count"] == 1

        db = SessionLocal()
        try:
            record = db.query(SeamlessOrder).one()
            assert record.order_no == "2612010863084632"
            assert record.emp_no == "KF770001"
            assert record.order_date == date(2026, 12, 1)
            assert record.finish_date == date(2026, 12, 7)
            assert record.product_name == "全国一家亲异地宽带300M产品"
            assert record.bandwidth_speed == "300"
            assert record.month == "202612"
            assert record.cb_order_no == "5926120786437297"
            assert record.is_completed == "是"
        finally:
            db.close()

    def test_import_csv_prefers_latest_partition(self):
        rows = [
            _csv_row(
                order_no="2612010867883389",
                product="新竣工产品",
                order_status="竣工",
                partition="24",
                change_flag="更新",
            ),
            _csv_row(
                order_no="2612010867883389",
                product="旧在途产品",
                order_status="在途",
                partition="23",
            ),
        ]
        resp = _upload_csv(_make_csv(rows))
        assert resp.status_code == 200, resp.text
        assert resp.json()["count"] == 1

        db = SessionLocal()
        try:
            record = db.query(SeamlessOrder).one()
            assert record.product_name == "新竣工产品"
            assert record.order_status == "竣工"
        finally:
            db.close()

    def test_import_csv_replaces_dates_and_skips_invalid_rows(self):
        rows = [
            _csv_row(order_no="OD0101", order_date="2026/12/1"),
            _csv_row(order_no="OD0102", order_date="2026/12/2"),
            _csv_row(order_no="OD0103", order_date="not-a-date"),
            _csv_row(order_no="", order_date="2026/12/2"),
        ]
        resp = _upload_csv(_make_csv(rows, encoding="utf-8-sig"))
        assert resp.status_code == 200, resp.text
        assert resp.json()["count"] == 2

        rows2 = [_csv_row(order_no="OD0201", order_date="2026/12/2")]
        resp2 = _upload_csv(_make_csv(rows2))
        assert resp2.status_code == 200, resp2.text
        db = SessionLocal()
        try:
            records = db.query(SeamlessOrder).order_by(SeamlessOrder.order_no).all()
            assert [r.order_no for r in records] == ["OD0101", "OD0201"]
        finally:
            db.close()

    def test_import_csv_missing_required_header(self):
        csv_bytes = io.BytesIO("下单新客服工号,地市名称\nKF770001,南宁\n".encode("gbk"))
        resp = _upload_csv(csv_bytes, filename="bad.csv")
        assert resp.status_code == 400
        assert "无缝订单表头" in resp.json()["detail"]


    def test_import_csv_completion_uses_order_status_and_cb_finish_time(self):
        rows = [
            _csv_row(
                order_no="OD0001",
                order_status="竣工",
                finish_time="2026/12/9 10:00",
                cb_finish_time="2026/12/7 12:43",
            ),
            _csv_row(
                order_no="OD0002",
                order_status="在途",
                finish_time="2026/12/1 10:00",
                cb_finish_time="",
            ),
            _csv_row(
                order_no="OD0003",
                order_status="退单",
                finish_time="2026/12/1 10:00",
                cb_finish_time="",
            ),
            _csv_row(
                order_no="OD0004",
                order_status="竣工",
                finish_time="2026/12/8 11:00",
                cb_finish_time="",
            ),
        ]
        resp = _upload_csv(_make_csv(rows))
        assert resp.status_code == 200, resp.text

        db = SessionLocal()
        try:
            records = {r.order_no: r for r in db.query(SeamlessOrder).all()}
            assert records["OD0001"].is_completed == "是"
            assert records["OD0001"].finish_date == date(2026, 12, 7)
            assert records["OD0002"].is_completed == "否"
            assert records["OD0002"].finish_date is None
            assert records["OD0003"].is_completed == "否"
            assert records["OD0003"].finish_date is None
            assert records["OD0004"].is_completed == "是"
            assert records["OD0004"].finish_date == date(2026, 12, 8)
        finally:
            db.close()

    def test_import_csv_report_completed_is_subset_of_recommend(self):
        db = SessionLocal()
        try:
            _create_test_employees(db)
        finally:
            db.close()
        rows = [
            _csv_row(order_no="OD0001", emp_no="KF770001", order_date="2026/12/1", order_status="竣工"),
            _csv_row(order_no="OD0002", emp_no="KF770001", order_date="2026/12/1", order_status="在途"),
        ]
        resp = _upload_csv(_make_csv(rows))
        assert resp.status_code == 200, resp.text

        report = client.get("/api/broadband/report", params={
            "start_date": "2026-12-01", "end_date": "2026-12-01"
        })
        assert report.status_code == 200, report.text
        stats = report.json()["stats"]
        assert stats["total_recommend"] == 2
        assert stats["total_completed"] == 1


class TestBroadbandList:

    def setup_method(self):
        db = SessionLocal()
        try:
            _clean_tables(db)
            _create_test_employees(db)
            records = [
                SeamlessOrder(order_no="OD0001", emp_no="KF770001", order_date=date(2026, 6, 28),
                              finish_date=date(2026, 6, 29),
                              is_completed="是", is_excluded="否", is_duplicate="否",
                              city="南宁", import_batch="b1"),
                SeamlessOrder(order_no="OD0002", emp_no="KF770002", order_date=date(2026, 6, 28),
                              is_completed="否", is_excluded="否", is_duplicate="否",
                              city="柳州", import_batch="b1"),
                SeamlessOrder(order_no="OD0003", emp_no="KF770001", order_date=date(2026, 6, 29),
                              is_completed="是", is_excluded="否", is_duplicate="否",
                              city="南宁", import_batch="b2"),
            ]
            for r in records:
                db.add(r)
            db.commit()
        finally:
            db.close()

    def test_list_all(self):
        resp = client.get("/api/broadband/orders")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 3
        assert len(data["items"]) == 3

    def test_list_filter_by_date_range(self):
        resp = client.get("/api/broadband/orders", params={"start_date": "2026-06-29", "end_date": "2026-06-29"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    def test_list_returns_finish_date(self):
        resp = client.get("/api/broadband/orders", params={"emp_no": "KF770001"})
        assert resp.status_code == 200
        items = {i["order_no"]: i for i in resp.json()["items"]}
        assert items["OD0001"]["finish_date"] == "2026-06-29"
        assert items["OD0003"]["finish_date"] is None

    def test_list_filter_by_emp_no(self):
        resp = client.get("/api/broadband/orders", params={"emp_no": "KF770001"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 2

    def test_list_filter_by_batch(self):
        resp = client.get("/api/broadband/orders", params={"import_batch": "b2"})
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    def test_list_filter_by_name(self):
        resp = client.get("/api/broadband/orders", params={"name": "张三"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 2
        assert all(i["name"] == "张三" for i in data["items"])

    def test_list_pagination(self):
        resp = client.get("/api/broadband/orders", params={"page": 1, "limit": 2})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) == 2
        assert data["total"] == 3

    def test_delete_by_id(self):
        db = SessionLocal()
        try:
            o = db.query(SeamlessOrder).first()
            oid = o.id
        finally:
            db.close()
        resp = client.delete(f"/api/broadband/orders/{oid}")
        assert resp.status_code == 200
        db = SessionLocal()
        try:
            assert db.query(SeamlessOrder).count() == 2
        finally:
            db.close()

    def test_delete_not_found(self):
        resp = client.delete("/api/broadband/orders/99999")
        assert resp.status_code == 404

    def test_delete_by_date(self):
        resp = client.delete("/api/broadband/orders/by-date", params={"date": "2026-06-28"})
        assert resp.status_code == 200
        assert resp.json()["count"] == 2
        db = SessionLocal()
        try:
            assert db.query(SeamlessOrder).count() == 1
        finally:
            db.close()

    def test_delete_by_date_invalid_format(self):
        resp = client.delete("/api/broadband/orders/by-date", params={"date": "not-a-date"})
        assert resp.status_code == 400

    def test_delete_by_batch(self):
        resp = client.delete("/api/broadband/orders/import/b1")
        assert resp.status_code == 200
        assert resp.json()["count"] == 2
        db = SessionLocal()
        try:
            assert db.query(SeamlessOrder).count() == 1
        finally:
            db.close()


class TestBroadbandCompare:

    def setup_method(self):
        db = SessionLocal()
        try:
            _clean_tables(db)
            _create_test_employees(db)
            records = [
                # 张三：6月下单4单，按竣工日期3单（含1单5月下单、6月竣工）
                SeamlessOrder(order_no="OD0001", emp_no="KF770001", order_date=date(2026, 6, 28),
                              finish_date=date(2026, 6, 29), is_completed="是",
                              is_excluded="否", is_duplicate="否", city="南宁"),
                SeamlessOrder(order_no="OD0002", emp_no="KF770001", order_date=date(2026, 6, 28),
                              finish_date=date(2026, 7, 1), is_completed="是",
                              is_excluded="否", is_duplicate="否", city="南宁"),
                SeamlessOrder(order_no="OD0003", emp_no="KF770001", order_date=date(2026, 6, 28),
                              finish_date=None, is_completed="否",
                              is_excluded="否", is_duplicate="否", city="南宁"),
                SeamlessOrder(order_no="OD0004", emp_no="KF770001", order_date=date(2026, 6, 30),
                              finish_date=date(2026, 6, 30), is_completed="是",
                              is_excluded="否", is_duplicate="否", city="南宁"),
                SeamlessOrder(order_no="OD0005", emp_no="KF770001", order_date=date(2026, 5, 30),
                              finish_date=date(2026, 6, 25), is_completed="是",
                              is_excluded="否", is_duplicate="否", city="南宁"),
                # 李四：按竣工日期无成功单，按下单日期有1单竣工
                SeamlessOrder(order_no="OD0007", emp_no="KF770002", order_date=date(2026, 6, 29),
                              finish_date=None, is_completed="是",
                              is_excluded="否", is_duplicate="否", city="柳州"),
                SeamlessOrder(order_no="OD0008", emp_no="KF770002", order_date=date(2026, 6, 29),
                              finish_date=date(2026, 6, 29), is_completed="否",
                              is_excluded="否", is_duplicate="否", city="柳州"),
                # 剔除/重复/离职不计入
                SeamlessOrder(order_no="OD0009", emp_no="KF770002", order_date=date(2026, 6, 29),
                              finish_date=date(2026, 6, 29), is_completed="是",
                              is_excluded="是", is_duplicate="否", city="柳州"),
                SeamlessOrder(order_no="OD0010", emp_no="KF770002", order_date=date(2026, 6, 29),
                              finish_date=date(2026, 6, 29), is_completed="是",
                              is_excluded="否", is_duplicate="是", city="柳州"),
                SeamlessOrder(order_no="OD0011", emp_no="KF770005", order_date=date(2026, 6, 28),
                              finish_date=date(2026, 6, 28), is_completed="是",
                              is_excluded="否", is_duplicate="否", city="南宁"),
            ]
            for r in records:
                db.add(r)
            db.commit()
        finally:
            db.close()

    def test_compare_aggregates_by_order_and_finish_date(self):
        resp = client.get("/api/broadband/report/compare", params={
            "start_date": "2026-06-01", "end_date": "2026-06-30"
        })
        assert resp.status_code == 200
        data = resp.json()
        stats = data["stats"]
        assert stats["total_people"] == 2
        assert stats["total_recommend"] == 6
        assert stats["total_completed_by_order"] == 4
        assert stats["total_completed_by_finish"] == 3
        assert stats["total_diff"] == -1
        assert stats["avg_success_rate_by_order"] == round(4 / 6, 4)
        assert stats["avg_success_rate_by_finish"] == round(3 / 6, 4)
        assert stats["total_points_by_order"] == 4 * 2 + 3 * 10 + 2 * 2 + 1 * 10
        assert stats["total_points_by_finish"] == 4 * 2 + 3 * 10 + 2 * 2

        items = {i["emp_no"]: i for i in data["items"]}
        zs = items["KF770001"]
        assert zs["recommend"] == 4
        assert zs["completed_by_order"] == 3
        assert zs["completed_by_finish"] == 3
        assert zs["diff"] == 0
        assert zs["success_rate_by_order"] == round(3 / 4, 4)
        assert zs["success_rate_by_finish"] == round(3 / 4, 4)

        ls = items["KF770002"]
        assert ls["recommend"] == 2
        assert ls["completed_by_order"] == 1
        assert ls["completed_by_finish"] == 0
        assert ls["diff"] == -1
        assert ls["points_by_order"] == 2 * 2 + 1 * 10
        assert ls["points_by_finish"] == 2 * 2

    def test_compare_cross_period_completion(self):
        resp = client.get("/api/broadband/report/compare", params={
            "start_date": "2026-07-01", "end_date": "2026-07-31"
        })
        assert resp.status_code == 200
        data = resp.json()
        stats = data["stats"]
        assert stats["total_people"] == 1
        assert stats["total_recommend"] == 0
        assert stats["total_completed_by_order"] == 0
        assert stats["total_completed_by_finish"] == 1
        assert stats["total_diff"] == 1

        item = data["items"][0]
        assert item["emp_no"] == "KF770001"
        assert item["recommend"] == 0
        assert item["completed_by_finish"] == 1
        assert item["points_by_finish"] == 10

    def test_compare_filters_by_team_city_and_emp_no(self):
        resp = client.get("/api/broadband/report/compare", params={
            "start_date": "2026-06-01", "end_date": "2026-06-30", "team": "云网二组"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert [i["emp_no"] for i in data["items"]] == ["KF770002"]

        resp = client.get("/api/broadband/report/compare", params={
            "start_date": "2026-06-01", "end_date": "2026-06-30", "city": "南宁"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert [i["emp_no"] for i in data["items"]] == ["KF770001"]

        resp = client.get("/api/broadband/report/compare", params={
            "start_date": "2026-06-01", "end_date": "2026-06-30", "emp_no": "KF770002"
        })
        assert resp.status_code == 200
        assert resp.json()["stats"]["total_people"] == 1

    def test_compare_dedupes_by_order_no(self):
        db = SessionLocal()
        try:
            db.add(SeamlessOrder(
                order_no="OD0001", emp_no="KF770001", order_date=date(2026, 6, 28),
                finish_date=date(2026, 6, 29), is_completed="是",
                is_excluded="否", is_duplicate="否", city="南宁",
            ))
            db.commit()
        finally:
            db.close()

        resp = client.get("/api/broadband/report/compare", params={
            "start_date": "2026-06-01", "end_date": "2026-06-30"
        })
        data = resp.json()
        assert data["stats"]["total_recommend"] == 6
        assert data["stats"]["total_completed_by_finish"] == 3

    def test_compare_export_csv(self):
        resp = client.get("/api/broadband/report/compare/export", params={
            "start_date": "2026-06-01", "end_date": "2026-06-30"
        })
        assert resp.status_code == 200
        lines = resp.content.decode("utf-8").strip().splitlines()
        assert lines[0] == "工号,姓名,班组,部门,推荐量(按下单日期),成功推荐(按下单日期),成功推荐(按竣工日期),差异,下单口径成功率(%),竣工口径成功率(%),下单口径积分,竣工口径积分"
        zs_line = next(line for line in lines if "KF770001" in line)
        assert zs_line.split(",")[4:8] == ["4", "3", "3", "0"]


class TestBroadbandReport:

    def setup_method(self):
        db = SessionLocal()
        try:
            _clean_tables(db)
            _create_test_employees(db)
            records = [
                # 张三(KF770001): 4单 3竣工
                SeamlessOrder(order_no="OD0001", emp_no="KF770001", order_date=date(2026, 6, 28),
                              is_completed="是", is_excluded="否", is_duplicate="否", city="南宁"),
                SeamlessOrder(order_no="OD0002", emp_no="KF770001", order_date=date(2026, 6, 28),
                              is_completed="是", is_excluded="否", is_duplicate="否", city="南宁"),
                SeamlessOrder(order_no="OD0003", emp_no="KF770001", order_date=date(2026, 6, 28),
                              is_completed="否", is_excluded="否", is_duplicate="否", city="南宁"),
                SeamlessOrder(order_no="OD0004", emp_no="KF770001", order_date=date(2026, 6, 29),
                              is_completed="是", is_excluded="否", is_duplicate="否", city="南宁"),
                # 李四(KF770002): 1单 0竣工
                SeamlessOrder(order_no="OD0005", emp_no="KF770002", order_date=date(2026, 6, 28),
                              is_completed="否", is_excluded="否", is_duplicate="否", city="柳州"),
                # 被剔除/重复单不计入
                SeamlessOrder(order_no="OD0006", emp_no="KF770001", order_date=date(2026, 6, 28),
                              is_completed="是", is_excluded="是", is_duplicate="否", city="南宁"),
                SeamlessOrder(order_no="OD0007", emp_no="KF770002", order_date=date(2026, 6, 28),
                              is_completed="是", is_excluded="否", is_duplicate="是", city="柳州"),
                # 离职员工不计入
                SeamlessOrder(order_no="OD0008", emp_no="KF770005", order_date=date(2026, 6, 28),
                              is_completed="是", is_excluded="否", is_duplicate="否", city="南宁"),
            ]
            for r in records:
                db.add(r)
            db.commit()
        finally:
            db.close()

    def test_report_aggregates_and_rate(self):
        resp = client.get("/api/broadband/report", params={"start_date": "2026-06-28", "end_date": "2026-06-29"})
        assert resp.status_code == 200
        data = resp.json()
        stats = data["stats"]
        assert stats["total_people"] == 2
        assert stats["total_recommend"] == 5
        assert stats["total_completed"] == 3
        assert stats["avg_success_rate"] == round(3 / 5, 4)
        # 积分 = 推荐量×2 + 成功推荐×10
        assert stats["total_points"] == 5 * 2 + 3 * 10

        items = {i["emp_no"]: i for i in data["items"]}
        zs = items["KF770001"]
        assert zs["name"] == "张三"
        assert zs["recommend"] == 4
        assert zs["completed"] == 3
        assert zs["success_rate"] == round(3 / 4, 4)
        assert zs["points"] == 4 * 2 + 3 * 10
        assert zs["team"] == "云网一组"

        ls = items["KF770002"]
        assert ls["recommend"] == 1
        assert ls["completed"] == 0
        assert ls["success_rate"] == 0
        assert ls["points"] == 1 * 2 + 0 * 10

    def test_report_points_respects_custom_config(self):
        db = SessionLocal()
        original = None
        try:
            row = db.query(SalaryConfig).filter(SalaryConfig.rule_key == "points_formula").first()
            if row:
                original = row.rule_data
                row.rule_data = '{"recommend_coeff": 1, "completed_coeff": 100}'
            else:
                db.add(SalaryConfig(rule_key="points_formula",
                                    rule_data='{"recommend_coeff": 1, "completed_coeff": 100}'))
            db.commit()
        finally:
            db.close()

        try:
            resp = client.get("/api/broadband/report", params={"start_date": "2026-06-28", "end_date": "2026-06-29"})
            data = resp.json()
            items = {i["emp_no"]: i for i in data["items"]}
            assert items["KF770001"]["points"] == 4 * 1 + 3 * 100
            assert items["KF770002"]["points"] == 1 * 1 + 0 * 100
            assert data["stats"]["total_points"] == (4 + 300) + 1
        finally:
            db = SessionLocal()
            try:
                row = db.query(SalaryConfig).filter(SalaryConfig.rule_key == "points_formula").first()
                if row:
                    if original is None:
                        db.delete(row)
                    else:
                        row.rule_data = original
                db.commit()
            finally:
                db.close()

    def test_report_dedupes_by_order_no(self):
        db = SessionLocal()
        try:
            db.add(SeamlessOrder(order_no="OD0001", emp_no="KF770001", order_date=date(2026, 6, 28),
                                 is_completed="是", is_excluded="否", is_duplicate="否", city="南宁"))
            db.commit()
        finally:
            db.close()

        resp = client.get("/api/broadband/report", params={"start_date": "2026-06-28", "end_date": "2026-06-29"})
        data = resp.json()
        assert data["stats"]["total_recommend"] == 5

    def test_report_empty_range(self):
        resp = client.get("/api/broadband/report", params={"start_date": "2025-01-01", "end_date": "2025-01-31"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["stats"]["total_people"] == 0
        assert len(data["items"]) == 0

    def test_report_filter_by_name(self):
        resp = client.get("/api/broadband/report", params={
            "start_date": "2026-06-28", "end_date": "2026-06-29", "name": "张三"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["stats"]["total_people"] == 1
        assert data["items"][0]["emp_no"] == "KF770001"

    def test_report_filter_by_emp_no(self):
        resp = client.get("/api/broadband/report", params={
            "start_date": "2026-06-28", "end_date": "2026-06-29", "emp_no": "KF770002"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["stats"]["total_people"] == 1
        assert data["items"][0]["emp_no"] == "KF770002"

    def test_report_filter_by_team(self):
        resp = client.get("/api/broadband/report", params={
            "start_date": "2026-06-28", "end_date": "2026-06-29", "team": "云网一组"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["stats"]["total_people"] == 1
        assert data["items"][0]["emp_no"] == "KF770001"

    def test_report_filter_by_team_prefix(self):
        """班级前缀(云网)应同时匹配 云网一组/云网二组"""
        resp = client.get("/api/broadband/report", params={
            "start_date": "2026-06-28", "end_date": "2026-06-29", "team_prefix": "云网"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["stats"]["total_people"] == 2
        assert {i["emp_no"] for i in data["items"]} == {"KF770001", "KF770002"}

    def test_report_filter_by_city(self):
        resp = client.get("/api/broadband/report", params={
            "start_date": "2026-06-28", "end_date": "2026-06-29", "city": "柳州"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["stats"]["total_people"] == 1
        assert data["items"][0]["emp_no"] == "KF770002"

    def test_report_sorted_by_recommend(self):
        resp = client.get("/api/broadband/report", params={"start_date": "2026-06-28", "end_date": "2026-06-29"})
        data = resp.json()
        items = data["items"]
        assert items[0]["emp_no"] == "KF770001"
        assert items[0]["recommend"] >= items[1]["recommend"]

    def test_report_export_csv(self):
        resp = client.get("/api/broadband/report/export", params={
            "start_date": "2026-06-28", "end_date": "2026-06-29"
        })
        assert resp.status_code == 200
        content = resp.content.decode("utf-8")
        lines = content.strip().splitlines()
        assert lines[0] == "工号,姓名,班组,部门,推荐量,成功推荐,成功率(%),积分"
        assert any("KF770001" in line and "3" in line.split(",")[5] for line in lines)
        zs_line = next(line for line in lines if "KF770001" in line)
        assert zs_line.split(",")[7] == "38"

    def test_report_month_resolves_full_month(self):
        resp = client.get("/api/broadband/report", params={"year_month": "2026-06"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["stats"]["total_recommend"] == 5

    def test_report_export_csv_header_only_when_empty(self):
        resp = client.get("/api/broadband/report/export", params={
            "start_date": "2025-01-01", "end_date": "2025-01-31"
        })
        assert resp.status_code == 200
        lines = resp.content.decode("utf-8").strip().splitlines()
        assert len(lines) == 1