"""Standard engineering delivery packages and verified draft import.

The package is a portable exchange artifact, not a claim of compatibility with
any vendor-specific SCADA project format. Only Python's standard library is used.
"""
from __future__ import annotations

import base64
import binascii
import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime

from . import assurance, workflow

PACKAGE_TYPE = "zutaizhigou-engineering-package"
PACKAGE_VERSION = "1.0"
MAX_ARCHIVE_BYTES = 2_500_000
MAX_FILE_BYTES = 4_000_000
MAX_TOTAL_BYTES = 12_000_000
MAX_FILES = 32


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")


def _safe_cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def _csv_bytes(fields, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(fields), extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: _safe_cell(row.get(key)) for key in fields})
    return stream.getvalue().encode("utf-8-sig")


def _binding_rows(project):
    rows = []

    def add(page, widget_id, device_id, kind, point_id):
        if point_id:
            rows.append({"pageId": page["id"], "pageName": page.get("name", ""),
                         "widgetId": widget_id, "deviceId": device_id or "",
                         "bindingType": kind, "pointId": point_id})

    for page in project.get("pages", []):
        for widget in page.get("widgets", []):
            wid, did = widget.get("id", ""), widget.get("deviceId", "")
            for field, kind in (("primaryPointId", "primary"), ("runPointId", "run"),
                                ("onlinePointId", "online"), ("freqPointId", "frequency")):
                add(page, wid, did, kind, widget.get(field))
            for point_id in widget.get("secondaryPointIds", []):
                add(page, wid, did, "secondary", point_id)
            for point_id in widget.get("points", []):
                add(page, wid, did, "scope", point_id)
        for group, kind in (("kpis", "kpi"), ("series", "trend")):
            for item in page.get(group, []):
                point_id = item.get("pointId") if isinstance(item, dict) else item
                add(page, "", "", kind, point_id)
    return rows


def export_package(project, software_version):
    """Build a standard ZIP containing editable source and six delivery views."""
    inp = workflow.raw_input(project)
    pages = project.get("pages", [])
    widget_rows = []
    page_rows = []
    for page in pages:
        widgets = page.get("widgets", [])
        page_rows.append({"pageId": page.get("id"), "pageName": page.get("name", ""),
                          "pageKind": page.get("kind", ""), "scene": page.get("scene", ""),
                          "description": page.get("description", ""), "width": page.get("width"),
                          "height": page.get("height"), "widgetCount": len(widgets)})
        for widget in widgets:
            widget_rows.append({"pageId": page.get("id"), "pageName": page.get("name", ""),
                                "widgetId": widget.get("id"), "widgetType": widget.get("type", ""),
                                "deviceId": widget.get("deviceId", ""), "x": widget.get("x"),
                                "y": widget.get("y"), "width": widget.get("w"),
                                "height": widget.get("h"), "layer": widget.get("layer")})

    table_specs = {
        "tables/devices.csv": (("id", "name", "type", "rawType", "typeLabel", "category", "group"), project.get("devices", [])),
        "tables/connections.csv": (("from", "to", "kind", "label"), project.get("connections", [])),
        "tables/points.csv": (("id", "deviceId", "tag", "name", "kind", "unit", "min", "max", "init",
                                  "alarmLow", "alarmHigh", "writable", "precision", "counter"), project.get("points", [])),
        "tables/alarms.csv": (("id", "pointId", "type", "threshold", "level", "message", "source"), project.get("alarms", [])),
        "tables/pages.csv": (("pageId", "pageName", "pageKind", "scene", "description", "width", "height", "widgetCount"), page_rows),
        "tables/widgets.csv": (("pageId", "pageName", "widgetId", "widgetType", "deviceId", "x", "y", "width", "height", "layer"), widget_rows),
        "tables/bindings.csv": (("pageId", "pageName", "widgetId", "deviceId", "bindingType", "pointId"), _binding_rows(project)),
    }
    raw = {name: _csv_bytes(fields, rows) for name, (fields, rows) in table_specs.items()}
    raw.update({
        "input.json": _json_bytes(inp),
        "project.json": _json_bytes(project),
        "review-summary.json": _json_bytes({
            "review": project.get("review", {"status": "pending"}),
            "publication": project.get("publication", {"status": "draft"}),
            "note": "这是导出时的本地复核摘要。导入成果包会生成待复核草稿，不继承原复核或发布状态。",
        }),
    })
    readme = (
        "组态智构 · 标准工程成果包\n"
        f"工程：{project.get('title', '')}\n版本：r{project.get('revision', 1)}\n导出时间：{_now()}\n\n"
        "内容：设备表、连接表、点表、告警规则表、页面清单、图元清单、绑定关系表、完整工程 JSON 与复核摘要。\n"
        "CSV 使用 UTF-8 BOM，可由 Excel 直接打开；公式前缀已按文本转义。\n"
        "input.json 是重新生成工程的精确输入；project.json 保存本次生成的页面与配置。\n"
        "在本系统导入 ZIP 时读取 input.json 和 project.json 中的人工修正，生成新的待复核草稿。\n"
        "若单独修改三张基础 CSV，请使用“输入与修改”中的分表导入，再检查并生成草稿。\n"
        "本格式是开放的中间交付格式，不宣称可直接导入任何厂商 SCADA 软件。\n"
        "manifest.json 提供 SHA-256 内容一致性校验，不提供数字签名或第三方认证。\n"
    )
    raw["README.txt"] = readme.encode("utf-8")
    manifest = {
        "packageType": PACKAGE_TYPE, "packageVersion": PACKAGE_VERSION,
        "softwareVersion": software_version, "rulesVersion": assurance.VERSION,
        "projectId": project["id"], "projectTitle": project.get("title", ""),
        "revision": project.get("revision", 1), "exportedAt": _now(),
        "configurationFingerprint": assurance.fingerprint(assurance.configuration(project)),
        "inputFingerprint": assurance.fingerprint(inp), "sourceOfTruth": "input.json",
        "counts": {"devices": len(project.get("devices", [])), "connections": len(project.get("connections", [])),
                   "points": len(project.get("points", [])), "alarms": len(project.get("alarms", [])),
                   "pages": len(pages), "widgets": len(widget_rows), "bindings": len(_binding_rows(project))},
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()},
    }
    raw["manifest.json"] = _json_bytes(manifest)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in raw.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _decode_archive(encoded):
    if not isinstance(encoded, str) or not encoded or len(encoded) > 3_500_000:
        raise ValueError("成果包数据无效或超过导入限制")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("成果包 Base64 数据无效") from None
    if not data or len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError("成果包不能为空，且压缩后不能超过 2.5MB")
    return data


def _read_json(data, name):
    try:
        value = json.loads(data.decode("utf-8-sig"), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("不允许 NaN")))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"成果包 {name} 不是合法 JSON：{exc}") from None
    if not isinstance(value, dict):
        raise ValueError(f"成果包 {name} 必须是 JSON 对象")
    return value


def import_package(encoded):
    """Verify every archived file, then return only source needed for a new draft."""
    data = _decode_archive(encoded)
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError):
        raise ValueError("请选择有效的组态智构标准工程成果包 ZIP") from None
    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if not infos or len(infos) > MAX_FILES:
            raise ValueError("成果包文件数量无效")
        names = set()
        total = 0
        for info in infos:
            name = info.filename
            if name in names or name.startswith(("/", "\\")) or "\\" in name or any(part in ("", ".", "..") for part in name.split("/")):
                raise ValueError("成果包包含重复或不安全的文件路径")
            names.add(name)
            if info.flag_bits & 0x1 or info.file_size > MAX_FILE_BYTES:
                raise ValueError(f"成果包文件 {name} 加密或超过 4MB")
            total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise ValueError("成果包解压后不能超过 12MB")
        contents = {}
        for info in infos:
            with archive.open(info) as stream:
                payload = stream.read(MAX_FILE_BYTES + 1)
            if len(payload) > MAX_FILE_BYTES:
                raise ValueError(f"成果包文件 {info.filename} 超过 4MB")
            contents[info.filename] = payload
    for required in ("manifest.json", "input.json", "project.json"):
        if required not in contents:
            raise ValueError("成果包缺少 " + required)
    manifest = _read_json(contents["manifest.json"], "manifest.json")
    if manifest.get("packageType") != PACKAGE_TYPE or manifest.get("packageVersion") != PACKAGE_VERSION:
        raise ValueError("不是受支持的标准工程成果包版本；原证据包请使用其中的 input.json 导入")
    hashes = manifest.get("files")
    if not isinstance(hashes, dict) or set(hashes) != set(contents) - {"manifest.json"}:
        raise ValueError("成果包清单与实际文件不一致")
    for name, expected in hashes.items():
        if not isinstance(expected, str) or hashlib.sha256(contents[name]).hexdigest() != expected:
            raise ValueError(f"成果包校验失败：{name} 已被修改或损坏")
    inp = _read_json(contents["input.json"], "input.json")
    check = assurance.preflight(inp)
    if not check["ok"]:
        first = next(issue for issue in check["issues"] if issue["level"] == "error")
        raise ValueError(f"成果包输入校验失败：{first['path']}：{first['message']}")
    project = _read_json(contents["project.json"], "project.json")
    overrides = project.get("overrides", {})
    if not isinstance(overrides, dict):
        raise ValueError("成果包 project.json 的 overrides 必须是对象")
    return {
        "input": inp, "overrides": overrides,
        "source": {"title": manifest.get("projectTitle", ""), "revision": manifest.get("revision", 1),
                   "packageVersion": PACKAGE_VERSION, "reviewInherited": False,
                   "verifiedFiles": len(contents)},
    }
