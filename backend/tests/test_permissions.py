import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.permissions import (
    PERMISSION_REGISTRY,
    get_all_permission_keys,
    get_default_permissions,
)


def test_registry_contains_salary_config():
    assert "salary_config" in PERMISSION_REGISTRY
    assert PERMISSION_REGISTRY["salary_config"]["label"] == "绩效配置"
    assert "view" in PERMISSION_REGISTRY["salary_config"]["permissions"]


def test_registry_contains_workload():
    assert "workload" in PERMISSION_REGISTRY
    assert PERMISSION_REGISTRY["workload"]["label"] == "工作量详单"


def test_registry_contains_workload_report():
    assert "workload_report" in PERMISSION_REGISTRY
    assert PERMISSION_REGISTRY["workload_report"]["label"] == "团队管理"
    assert "view_call_salary" in PERMISSION_REGISTRY["workload_report"]["permissions"]
    assert "view_sat_salary" in PERMISSION_REGISTRY["workload_report"]["permissions"]
    assert "view_total_salary" in PERMISSION_REGISTRY["workload_report"]["permissions"]
    assert "view_gap" in PERMISSION_REGISTRY["workload_report"]["permissions"]
    assert "view_sat_diff" in PERMISSION_REGISTRY["workload_report"]["permissions"]


def test_registry_contains_agent():
    assert "agent" in PERMISSION_REGISTRY
    assert PERMISSION_REGISTRY["agent"]["label"] == "智能助手"
    assert "use" in PERMISSION_REGISTRY["agent"]["permissions"]
    assert "config" in PERMISSION_REGISTRY["agent"]["permissions"]


def test_all_keys_contains_salary_config():
    keys = get_all_permission_keys()
    assert "salary_config.view" in keys


def test_all_keys_contains_workload():
    keys = get_all_permission_keys()
    assert "workload.view" in keys
    assert "workload.upload" in keys
    assert "workload.delete" in keys


def test_all_keys_contains_new_permissions():
    keys = get_all_permission_keys()
    assert "reports.recalculate" in keys
    assert "reports.export" in keys
    assert "employees.export" in keys
    assert "system.export_logs" in keys
    assert "reports.dashboard_export" in keys
    assert "reports.efficiency_export" in keys
    assert "checkin_report.export" in keys
    assert "workload_report.export" in keys
    assert "workload_report.view_call_salary" in keys
    assert "workload_report.view_sat_salary" in keys
    assert "workload_report.view_total_salary" in keys
    assert "workload_report.view_gap" in keys
    assert "workload_report.view_sat_diff" in keys
    assert "agent.use" in keys
    assert "agent.config" in keys
    assert "system.config" in keys


def test_registry_contains_checkin_report_rename():
    assert PERMISSION_REGISTRY["checkin_report"]["label"] == "排班调度"


def test_registry_contains_system_config():
    assert "config" in PERMISSION_REGISTRY["system"]["permissions"]


def test_all_keys_count():
    keys = get_all_permission_keys()
    expected = 0
    for info in PERMISSION_REGISTRY.values():
        expected += len(info["permissions"])
    assert len(keys) == expected


def test_default_permissions_admin():
    perms = get_default_permissions("admin")
    assert perms["salary_config.view"] is True
    assert perms["workload.view"] is True
    assert perms["workload_report.view"] is True


def test_default_permissions_manager():
    perms = get_default_permissions("manager")
    assert perms["salary_config.view"] is True
    assert perms["workload.view"] is True
    assert perms["workload_report.view"] is True


def test_default_permissions_user():
    perms = get_default_permissions("user")
    assert perms["salary_config.view"] is True
    assert perms["workload.view"] is True
    assert perms["workload_report.view"] is True


def test_default_permissions_new_keys_admin():
    perms = get_default_permissions("admin")
    assert perms["reports.recalculate"] is True
    assert perms["reports.export"] is True
    assert perms["employees.export"] is True
    assert perms["system.export_logs"] is True
    assert perms["reports.dashboard_export"] is True
    assert perms["reports.efficiency_export"] is True
    assert perms["checkin_report.export"] is True
    assert perms["workload_report.export"] is True
    assert perms["workload_report.view_call_salary"] is True
    assert perms["workload_report.view_sat_salary"] is True
    assert perms["workload_report.view_total_salary"] is True
    assert perms["workload_report.view_gap"] is True
    assert perms["workload_report.view_sat_diff"] is True


def test_default_permissions_new_keys_manager():
    perms = get_default_permissions("manager")
    assert perms["reports.recalculate"] is True
    assert perms["reports.export"] is True
    assert perms["employees.export"] is True
    assert perms["reports.dashboard_export"] is True
    assert perms["reports.efficiency_export"] is True
    assert perms["checkin_report.export"] is True
    assert perms["workload_report.export"] is True
    assert perms["workload_report.view_call_salary"] is True
    assert perms["workload_report.view_sat_salary"] is True
    assert perms["workload_report.view_total_salary"] is True
    assert perms["workload_report.view_gap"] is True
    assert perms["workload_report.view_sat_diff"] is True
    assert perms["agent.use"] is True
    assert perms["agent.config"] is True


def test_default_permissions_new_keys_user():
    perms = get_default_permissions("user")
    assert perms["reports.recalculate"] is False
    assert perms["reports.export"] is False
    assert perms["employees.export"] is False
    assert perms["reports.dashboard_export"] is False
    assert perms["reports.efficiency_export"] is False
    assert perms["checkin_report.export"] is False
    assert perms["workload_report.export"] is False
    assert perms["workload_report.view_call_salary"] is False
    assert perms["workload_report.view_sat_salary"] is False
    assert perms["workload_report.view_total_salary"] is False
    assert perms["workload_report.view_gap"] is False
    assert perms["workload_report.view_sat_diff"] is False
    assert perms["agent.use"] is False
    assert perms["agent.config"] is False


def test_registry_contains_marketing():
    assert PERMISSION_REGISTRY["marketing"]["label"] == "营销明细"
    assert "view" in PERMISSION_REGISTRY["marketing"]["permissions"]
    assert "upload" in PERMISSION_REGISTRY["marketing"]["permissions"]
    assert "delete" in PERMISSION_REGISTRY["marketing"]["permissions"]
    assert "export" in PERMISSION_REGISTRY["marketing"]["permissions"]
    assert PERMISSION_REGISTRY["marketing_report"]["label"] == "营销统计"
    assert "export" in PERMISSION_REGISTRY["marketing_report"]["permissions"]
    assert PERMISSION_REGISTRY["marketing_overall"]["label"] == "总体营销"
    assert "export" in PERMISSION_REGISTRY["marketing_overall"]["permissions"]
    assert PERMISSION_REGISTRY["marketing_settings"]["label"] == "营销设置"
    assert "edit" in PERMISSION_REGISTRY["marketing_settings"]["permissions"]
    assert PERMISSION_REGISTRY["marketing_opening"]["label"] == "开口率明细"
    assert "upload" in PERMISSION_REGISTRY["marketing_opening"]["permissions"]
    assert "delete" in PERMISSION_REGISTRY["marketing_opening"]["permissions"]
    assert PERMISSION_REGISTRY["marketing_opening_report"]["label"] == "开口率报表"
    assert "export" in PERMISSION_REGISTRY["marketing_opening_report"]["permissions"]
    assert PERMISSION_REGISTRY["cross_marketing_report"]["label"] == "交叉营销日报"
    assert "view" in PERMISSION_REGISTRY["cross_marketing_report"]["permissions"]
    assert "export" in PERMISSION_REGISTRY["cross_marketing_report"]["permissions"]


def test_marketing_permission_defaults():
    admin = get_default_permissions("admin")
    user = get_default_permissions("user")
    for key in ["marketing.view", "marketing.upload", "marketing.delete", "marketing.export",
                "marketing_report.view", "marketing_report.export",
                "marketing_overall.view", "marketing_overall.export",
                "marketing_settings.view", "marketing_settings.edit",
                "marketing_opening.view", "marketing_opening.upload",
                "marketing_opening.delete", "marketing_opening.export",
                "marketing_opening_report.view", "marketing_opening_report.export",
                "cross_marketing_report.view", "cross_marketing_report.export"]:
        assert admin[key] is True
    assert user["marketing.view"] is True
    assert user["marketing_report.view"] is True
    assert user["marketing_overall.view"] is True
    assert user["marketing_settings.view"] is True
    assert user["marketing_opening.view"] is True
    assert user["marketing_opening_report.view"] is True
    assert user["cross_marketing_report.view"] is True
    assert user["marketing.upload"] is False
    assert user["marketing.delete"] is False
    assert user["marketing.export"] is False
    assert user["marketing_report.export"] is False
    assert user["marketing_overall.export"] is False
    assert user["marketing_settings.edit"] is False
    assert user["marketing_opening.upload"] is False
    assert user["marketing_opening.delete"] is False
    assert user["marketing_opening.export"] is False
    assert user["marketing_opening_report.export"] is False
    assert user["cross_marketing_report.export"] is False
