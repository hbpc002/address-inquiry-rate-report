"""合约到期提醒模块：花名册字段目录、模板导入与导出。"""
from __future__ import annotations

import hashlib
import io
import re
from copy import copy
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "contract_roster_template.xlsx"

FIELD_CATALOG = [
    {"key": "seq", "col": 1, "label": "序号", "group": "基本信息", "type": "number"},
    {"key": "name", "col": 2, "label": "姓名", "group": "基本信息", "type": "text"},
    {"key": "city", "col": 3, "label": "地市", "group": "基本信息", "type": "text"},
    {"key": "district", "col": 4, "label": "区县", "group": "基本信息", "type": "text"},
    {"key": "department", "col": 5, "label": "所属部门", "group": "基本信息", "type": "text"},
    {"key": "position_level", "col": 6, "label": "岗位及岗级", "group": "基本信息", "type": "text"},
    {"key": "employment_type", "col": 7, "label": "劳动关系", "group": "基本信息", "type": "text"},
    {"key": "contract_start_date", "col": 8, "label": "合同起始日期", "group": "合同信息", "type": "date"},
    {"key": "contract_end_date", "col": 9, "label": "合同终止日期", "group": "合同信息", "type": "text"},
    {"key": "onboard_date", "col": 10, "label": "入职日期", "group": "合同信息", "type": "date"},
    {"key": "regular_date", "col": 11, "label": "转正日期", "group": "合同信息", "type": "date"},
    {"key": "contract_end_time", "col": 12, "label": "合同终止时间", "group": "合同信息", "type": "text",
     "hint": "提醒依据；“无固定期限”按长期合约处理"},
    {"key": "contract_years", "col": 13, "label": "合同期限（年）", "group": "合同信息", "type": "text"},
    {"key": "id_card", "col": 14, "label": "身份证号码", "group": "证件信息", "type": "text"},
    {"key": "id_card_check", "col": 15, "label": "身份证自动校验结论", "group": "证件信息", "type": "text"},
    {"key": "id_expiry", "col": 16, "label": "证件有效期", "group": "证件信息", "type": "text"},
    {"key": "gender", "col": 17, "label": "性别", "group": "基本信息", "type": "text"},
    {"key": "birth_date", "col": 18, "label": "出生年月", "group": "基本信息", "type": "date"},
    {"key": "age", "col": 19, "label": "年龄", "group": "基本信息", "type": "number"},
    {"key": "ethnicity", "col": 20, "label": "民族", "group": "基本信息", "type": "text"},
    {"key": "marital_status", "col": 21, "label": "婚姻状况", "group": "基本信息", "type": "text"},
    {"key": "phone", "col": 22, "label": "联系电话", "group": "联系方式", "type": "text"},
    {"key": "email", "col": 23, "label": "邮箱", "group": "联系方式", "type": "text"},
    {"key": "salary", "col": 24, "label": "基本工资（元）", "group": "薪酬与银行", "type": "number"},
    {"key": "salary_type", "col": 25, "label": "计薪方式", "group": "薪酬与银行", "type": "text"},
    {"key": "bank_account", "col": 26, "label": "银行账号", "group": "薪酬与银行", "type": "text"},
    {"key": "bank_name", "col": 27, "label": "银行开户行", "group": "薪酬与银行", "type": "text"},
    {"key": "social_insurance", "col": 28, "label": "是否缴纳社保", "group": "社保福利", "type": "text"},
    {"key": "medical_insurance", "col": 29, "label": "是否缴纳医保", "group": "社保福利", "type": "text"},
    {"key": "housing_fund", "col": 30, "label": "是否缴纳公积金", "group": "社保福利", "type": "text"},
    {"key": "accident_insurance", "col": 31, "label": "意外险及保费（元/年）", "group": "社保福利", "type": "number"},
    {"key": "injury_insurance", "col": 32, "label": "是否缴纳单工伤险", "group": "社保福利", "type": "text"},
    {"key": "registered_address", "col": 33, "label": "户籍地址", "group": "地址与联系人", "type": "textarea"},
    {"key": "current_address", "col": 34, "label": "现居地址", "group": "地址与联系人", "type": "textarea"},
    {"key": "household_type", "col": 35, "label": "户口性质", "group": "地址与联系人", "type": "text"},
    {"key": "emergency_contact", "col": 36, "label": "紧急联系人及关系", "group": "地址与联系人", "type": "text"},
    {"key": "emergency_phone", "col": 37, "label": "紧急联系电话", "group": "地址与联系人", "type": "text"},
    {"key": "education", "col": 38, "label": "文化程度", "group": "教育经历", "type": "text"},
    {"key": "school", "col": 39, "label": "毕业学校", "group": "教育经历", "type": "text"},
    {"key": "graduation_date", "col": 40, "label": "毕业时间", "group": "教育经历", "type": "date"},
    {"key": "major", "col": 41, "label": "专业", "group": "教育经历", "type": "text"},
    {"key": "credential_check", "col": 42, "label": "学信网是否可查", "group": "教育经历", "type": "text"},
]
FIELD_BY_KEY = {item["key"]: item for item in FIELD_CATALOG}
FIELD_KEYS = [item["key"] for item in FIELD_CATALOG]
EXPECTED_HEADERS = {
    "A1": "序号",
    "B1": "姓名",
    "F1": "岗位及岗级",
    "H2": "合同起始日期",
    "I2": "合同终止日期",
    "L2": "合同终止时间",
    "N1": "身份证号码",
}


class TemplateFormatError(ValueError):
    pass


def _stringify(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return int(value) if value.is_integer() else value
    if isinstance(value, str):
        return value.strip()
    return value


def _parse_excel_serial_date(value: Any) -> date | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # 仅接受 1950-2200 年附近的 Excel 日期序列号，避免把年份等普通数字误判为日期。
    if value < 18264 or value > 109574:
        return None
    try:
        parsed = from_excel(value)
    except Exception:
        return None
    if isinstance(parsed, datetime):
        return parsed.date()
    if isinstance(parsed, date):
        return parsed
    return None


def normalize_roster_data(raw: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for field in FIELD_CATALOG:
        key = field["key"]
        value = _stringify(raw.get(key))
        if key in {"id_card", "phone", "bank_account", "emergency_phone", "id_expiry"} and value != "":
            value = str(value)
        if field["type"] == "number" and value not in ("", None):
            try:
                num = float(value)
                value = int(num) if num.is_integer() else num
            except (TypeError, ValueError):
                pass
        if field["type"] == "date" and value not in ("", None):
            parsed_date = parse_iso_date(value)
            if parsed_date:
                value = parsed_date.isoformat()
        data[key] = value
    return data


def parse_contract_end(value: Any) -> tuple[str, date | None, str]:
    """返回 (kind, normalized_date, raw_display)。kind: open_ended/fixed/invalid/blank。"""
    serial_date = _parse_excel_serial_date(value)
    if serial_date:
        display = serial_date.isoformat()
        return "fixed", serial_date, display
    raw = _stringify(value)
    display = str(raw).strip() if raw not in (None, "") else ""
    if not display:
        return "blank", None, ""
    normalized = re.sub(r"[\s\u3000]+", "", display)
    if normalized in {"无固定期限", "长期", "长期合约", "长期合同", "无固定期"}:
        return "open_ended", None, display
    if isinstance(value, datetime):
        return "fixed", value.date(), display
    if isinstance(value, date):
        return "fixed", value, display
    text = normalized
    match = re.fullmatch(r"(\d{4})[年./\-](\d{1,2})[月./\-](\d{1,2})日?", text)
    if match:
        try:
            return "fixed", date(int(match.group(1)), int(match.group(2)), int(match.group(3))), display
        except ValueError:
            return "invalid", None, display
    match = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", text)
    if match:
        try:
            return "fixed", date(int(match.group(1)), int(match.group(2)), int(match.group(3))), display
        except ValueError:
            return "invalid", None, display
    return "invalid", None, display


def parse_iso_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _parse_excel_serial_date(value)
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip().replace("/", "-").replace(".", "-")
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def make_subject_key(data: dict[str, Any]) -> str:
    id_card = str(data.get("id_card") or "").strip().upper()
    if id_card:
        source = f"id:{id_card}"
    else:
        phone = str(data.get("phone") or "").strip()
        name = str(data.get("name") or "").strip()
        department = str(data.get("department") or "").strip()
        source = f"person:{name}|{phone}|{department}"
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def derive_entry_fields(data: dict[str, Any]) -> dict[str, Any]:
    kind, end_date, raw = parse_contract_end(data.get("contract_end_time"))
    seq = data.get("seq")
    try:
        seq = int(seq) if seq not in (None, "") else None
    except (TypeError, ValueError):
        seq = None
    return {
        "seq": seq,
        "name": str(data.get("name") or "").strip(),
        "id_card": str(data.get("id_card") or "").strip() or None,
        "phone": str(data.get("phone") or "").strip() or None,
        "city": str(data.get("city") or "").strip() or None,
        "district": str(data.get("district") or "").strip() or None,
        "department": str(data.get("department") or "").strip() or None,
        "position_level": str(data.get("position_level") or "").strip() or None,
        "contract_end_raw": raw or None,
        "contract_end_date": end_date,
        "contract_kind": kind,
        "subject_key": make_subject_key(data),
        "data": data,
    }


def validate_template_headers(ws) -> None:
    missing = []
    for coord, expected in EXPECTED_HEADERS.items():
        value = ws[coord].value
        actual = str(value or "").strip()
        if actual != expected:
            missing.append(f"{coord} 应为“{expected}”")
    if missing:
        raise TemplateFormatError("上传文件不是指定的花名册模板：" + "；".join(missing))


def load_template_workbook(source: bytes | None = None):
    try:
        wb = load_workbook(io.BytesIO(source) if source is not None else TEMPLATE_PATH, data_only=True)
    except Exception as exc:
        raise TemplateFormatError("无法读取 Excel 文件，请确认是有效的 .xlsx 文件") from exc
    if not wb.worksheets:
        raise TemplateFormatError("Excel 文件不包含工作表")
    ws = wb.worksheets[0]
    validate_template_headers(ws)
    return wb, ws


def parse_roster_workbook(content: bytes, max_rows: int = 10000) -> dict[str, Any]:
    if not content:
        raise TemplateFormatError("上传文件为空")
    wb, ws = load_template_workbook(content)
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    total = 0
    for row_idx in range(3, ws.max_row + 1):
        raw_values = [ws.cell(row_idx, col).value for col in range(1, 43)]
        if all(v is None or str(v).strip() == "" for v in raw_values):
            continue
        total += 1
        if total > max_rows:
            raise TemplateFormatError(f"数据行超过 {max_rows} 行限制，请拆分后导入")
        raw_data = {FIELD_CATALOG[i]["key"]: raw_values[i] for i in range(42)}
        data = normalize_roster_data(raw_data)
        if not str(data.get("name") or "").strip():
            errors.append({"row": row_idx, "message": "姓名为空，已跳过"})
            continue
        kind, end_date, raw = parse_contract_end(data.get("contract_end_time"))
        if kind == "invalid":
            warnings.append({
                "row": row_idx,
                "name": data.get("name"),
                "message": f"合同终止时间“{raw}”无法识别，不会参与到期提醒",
            })
        elif kind == "blank":
            warnings.append({
                "row": row_idx,
                "name": data.get("name"),
                "message": "合同终止时间为空，不会参与到期提醒",
            })
        rows.append({
            "source_row": row_idx,
            "data": data,
            "contract_kind": kind,
            "contract_end_date": end_date.isoformat() if end_date else None,
        })
    return {
        "total_rows": total,
        "valid_rows": len(rows),
        "skipped_rows": len(errors),
        "warning_rows": len(warnings),
        "errors": errors[:200],
        "warnings": warnings[:200],
        "rows": rows,
    }


def _get_existing_data(entry) -> dict[str, Any]:
    return dict(entry.data or {})


def export_roster_workbook(entries) -> bytes:
    wb = load_workbook(TEMPLATE_PATH)
    ws = wb.worksheets[0]
    template_row = 3
    template_styles = {col: copy(ws.cell(template_row, col)._style) for col in range(1, 43)}
    template_height = ws.row_dimensions[template_row].height

    # 清空模板的示例行，再按数据量写入。
    for col in range(1, 43):
        ws.cell(template_row, col).value = None
        if ws.cell(template_row, col).comment:
            ws.cell(template_row, col).comment = None

    for index, entry in enumerate(entries, start=1):
        row_idx = template_row + index - 1
        if row_idx > template_row:
            ws.insert_rows(row_idx)
            if template_height:
                ws.row_dimensions[row_idx].height = template_height
        data = entry.data or {}
        for field in FIELD_CATALOG:
            col = field["col"]
            cell = ws.cell(row_idx, col)
            if row_idx == template_row:
                cell._style = copy(template_styles[col])
            else:
                cell._style = copy(template_styles[col])
            value = data.get(field["key"])
            if value is None:
                value = ""
            if field["type"] == "date" and value not in ("", None):
                parsed = parse_iso_date(value)
                if parsed:
                    value = parsed
            elif field["key"] == "contract_end_time" and value not in ("", None):
                # 原表该列通常是文本日期（如 2028.08.06），保留文本格式。
                value = str(value)
            elif field["type"] == "number" and value not in ("", None):
                try:
                    num = float(value)
                    value = int(num) if num.is_integer() else num
                except (TypeError, ValueError):
                    pass
            cell.value = value
            if isinstance(value, str) and value.startswith("="):
                cell.data_type = "s"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def column_letter(field: dict[str, Any]) -> str:
    return get_column_letter(field["col"])
