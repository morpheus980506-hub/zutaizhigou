"""Independent input/output checks and reproducible configuration comparisons.

This module never imports the generator. Passing these rules is not an expert
assessment, nor proof of compliance with every natural-language requirement.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import math
import re
from .catalog import resolve_connection_kind, resolve_device_type

VERSION = "1.0.0"
TABLES = ("devices", "connections", "points")


def fingerprint(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def finite(value):
    try:
        return not isinstance(value, bool) and math.isfinite(float(value))
    except (ValueError, TypeError, OverflowError):
        return False


def preflight(payload):
    issues = []

    def add(level, code, path, message):
        issues.append(dict(level=level, code=code, path=path, message=message))

    if not isinstance(payload, dict):
        add("error", "object_required", "$", "输入必须为 JSON 对象")
        return _result(issues)
    for key, cap in (("devices", 200), ("connections", 1000), ("points", 2000)):
        if not isinstance(payload.get(key), list):
            add("error", "array_required", key, "必须提供数组")
        elif len(payload[key]) > cap:
            add("error", "size_limit", key, f"本地演示版最多支持 {cap} 条，请拆分工程")
        elif any(not isinstance(v, dict) for v in payload[key]):
            add("error", "row_object", key, "每行必须为对象，不允许静默丢弃错误行")
    if any(i["level"] == "error" for i in issues):
        return _result(issues)
    if not payload["devices"] or not payload["points"]:
        add("error", "empty_table", "$", "至少需要一台设备和一个点位")
    for key, limit in (("name", 120), ("industry", 120), ("requirement", 20000)):
        if key in payload and (not isinstance(payload[key], str) or len(payload[key]) > limit):
            add("error", "text_length", key, f"必须是长度不超过 {limit} 的文本")
    if not str(payload.get("requirement", "")).strip():
        add("warning", "no_requirement", "requirement", "缺少需求原文，无法逐条人工核对需求")
    ids, names, types = set(), {}, {}
    for n, row in enumerate(payload["devices"]):
        path = f"devices[{n}]"
        did = row.get("id", row.get("deviceId", ""))
        if not isinstance(did, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", did):
            add("error", "device_id", path + ".id", "设备编号须为 1—64 位字母、数字、下划线或短横线")
            continue
        if did in ids:
            add("error", "duplicate_device", path + ".id", f"设备编号重复：{did}")
        ids.add(did)
        types[did] = resolve_device_type(str(row.get("type", row.get("rawType", ""))))
        name = str(row.get("name", did))
        names.setdefault(name, []).append(did)
        if not row.get("type") and not row.get("rawType"):
            add("warning", "missing_type", path + ".type", "缺少设备类型，将使用通用设备")
    seen, owned = set(), set()
    for n, row in enumerate(payload["points"]):
        path = f"points[{n}]"
        did = str(row.get("deviceId", row.get("device", "")))
        if did not in ids and len(names.get(did, [])) == 1:
            did = names[did][0]
        if did not in ids:
            add("error", "point_device", path + ".deviceId", "点位所属设备不存在或名称不唯一")
        owned.add(did)
        tag = row.get("tag", "")
        if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", tag):
            add("error", "point_tag", path + ".tag", "tag 须显式提供，限字母、数字和下划线")
            tag = str(tag)
        pid = did + "." + tag.upper()
        if pid in seen:
            add("error", "duplicate_point", path, f"点位编号重复：{pid}")
        seen.add(pid)
        if row.get("id") and row["id"] != pid:
            add("error", "point_id", path + ".id", f"点位 id 必须与 deviceId.tag 一致：{pid}")
        for key in ("min", "max", "init", "base", "alarmLow", "alarmHigh"):
            if row.get(key) is not None and row[key] != "" and not finite(row[key]):
                add("error", "finite_number", path + "." + key, "必须为有限数值，不接受 NaN、Infinity 或无效文本")
        lo, hi = row.get("min"), row.get("max")
        if finite(lo) and finite(hi):
            lo, hi = float(lo), float(hi)
            if hi <= lo:
                add("error", "range_order", path, "量程上限必须大于下限")
            for key in ("init", "base", "alarmLow", "alarmHigh"):
                if finite(row.get(key)) and not lo <= float(row[key]) <= hi:
                    add("error", "outside_range", path + "." + key, "数值超出量程，须修改后再生成")
        if finite(row.get("alarmLow")) and finite(row.get("alarmHigh")) and float(row["alarmLow"]) >= float(row["alarmHigh"]):
            add("error", "alarm_order", path, "告警下限必须小于上限")
        if "writable" in row and row["writable"] not in (True, False, 0, 1, "0", "1", "true", "false", "True", "False", "是", "否"):
            add("error", "boolean", path + ".writable", "可写标志须为 true / false")
        if any(row.get(k) in (None, "") for k in ("min", "max")) and str(row.get("kind", "")).lower() not in ("status", "control", "状态", "控制", "遥信", "遥控", "开关量", "do", "di"):
            add("warning", "inferred_range", path, "缺少量程，生成器将推定，必须人工核对")
    for did in sorted(ids - owned):
        add("warning", "device_without_point", "devices", f"设备 {did} 未配置点位")
    seen_conns = set()
    for n, row in enumerate(payload["connections"]):
        path = f"connections[{n}]"
        a, b = row.get("from"), row.get("to")
        if not isinstance(a, str) or not isinstance(b, str) or a not in ids or b not in ids:
            add("error", "connection_device", path, "连接端点必须使用已存在的设备编号")
            continue
        if a == b:
            add("error", "self_loop", path, "连接不允许指向自身")
        key = (a, b, resolve_connection_kind(row.get("kind"), types.get(a, ""), types.get(b, "")))
        if key in seen_conns:
            add("error", "duplicate_connection", path, "存在重复连接")
        seen_conns.add(key)
    return _result(issues)


def _result(issues):
    errors = sum(i["level"] == "error" for i in issues)
    return {"ok": errors == 0, "errors": errors, "warnings": len(issues) - errors, "issues": issues}


def requirement_thresholds(project):
    """Conservative literal comparisons, not a natural-language compliance proof.

    Match explicit point names and units only. Ambiguous/unmatched text is left
    for a reviewer instead of silently inventing thresholds or unit conversions.
    """
    text = project.get("requirement", "")
    rows, carry = [], []
    pattern = r"(不低于|不高于|低于|小于|高于|大于|超过)\s*(-?\d+(?:\.\d+)?)\s*([A-Za-z℃°/%³²]+)?"
    for m in re.finditer(pattern, text):
        prefix = re.split(r"[。；;，,、\n]", text[:m.start()])[-1][-100:]
        candidates = [(prefix.rfind(p["name"]), len(p["name"]), p) for p in project["points"] if p["name"] and p["name"] in prefix and p["kind"] == "measure"]
        if candidates:
            nearest = max((offset, size) for offset, size, _ in candidates)
            pts = [p for offset, size, p in candidates if (offset, size) == nearest]
            carry = pts
        else:
            pts = carry if prefix.strip() in ("或", "或者", "且", "并且") else []
        threshold, op, unit = float(m.group(2)), m.group(1), m.group(3) or ""
        key = "alarmLow" if op in ("低于", "小于") else "alarmHigh"
        normalize_unit = lambda s: str(s).lower().replace("℃", "°c")
        aligned = bool(pts) and op not in ("不低于", "不高于")
        aligned = aligned and all((not unit or normalize_unit(unit) == normalize_unit(p.get("unit", ""))) and p.get(key) is not None and abs(p[key] - threshold) < 1e-8 for p in pts)
        rows.append({"text": prefix + m.group(0), "operator": op, "expected": threshold, "unit": unit,
                     "pointIds": [p["id"] for p in pts], "configured": {p["id"]: p.get(key) for p in pts}, "status": "literal_match" if aligned else "needs_review"})
    return rows


def audit(project):
    issues = []
    def add(code, path, message, level="error"):
        issues.append(dict(code=code, path=path, message=message, level=level))
    devices, points = project["devices"], project["points"]
    dids, pids = {d["id"] for d in devices}, {p["id"] for p in points}
    by_point = {p["id"]: p for p in points}
    if len(dids) != len(devices) or len(pids) != len(points):
        add("duplicate_id", "$", "设备或点位编号重复")
    consumed, visible, rendered = set(), set(), set()
    source_edges = {c["id"]: c for c in project["connections"]}
    page_ids = set()
    for pg in project["pages"]:
        path = "pages." + pg["id"]
        if pg["id"] in page_ids:
            add("duplicate_page", path, "页面编号重复")
        page_ids.add(pg["id"])
        widgets = pg.get("widgets", [])
        widget_ids = set()
        for w in widgets:
            wp = path + "." + w["id"]
            if w["id"] in widget_ids:
                add("duplicate_widget", wp, "图元编号重复")
            widget_ids.add(w["id"])
            visible.add(w["deviceId"])
            if w["deviceId"] not in dids:
                add("widget_device", wp, "图元引用不存在的设备")
            refs = list(w.get("points", [])) + list(w.get("secondaryPointIds", []))
            refs += [w[k] for k in ("primaryPointId", "runPointId", "onlinePointId", "freqPointId") if w.get(k)]
            for ref in refs:
                if ref not in pids:
                    add("dangling_binding", wp, f"引用不存在的点位：{ref}")
                consumed.add(ref)
            # The device inspector consumes every point belonging to a visible device.
            consumed.update(p["id"] for p in points if p["deviceId"] == w["deviceId"])
            valid = all(finite(w.get(k)) for k in ("x", "y", "w", "h"))
            valid = valid and finite(pg.get("width")) and finite(pg.get("height"))
            if not valid or min(w["x"], w["y"]) < 0 or min(w["w"], w["h"]) <= 0 or w["x"] + w["w"] > pg["width"] or w["y"] + w["h"] > pg["height"]:
                add("layout_bounds", wp, "图元位置、尺寸无效或越出画布")
        for i, a in enumerate(widgets):
            for b in widgets[i+1:]:
                if all(finite(w.get(k)) for w in (a, b) for k in ("x", "y", "w", "h")) and a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]:
                    add("layout_overlap", path, f"图元重叠：{a['deviceId']} / {b['deviceId']}")
        local_devices = {w["deviceId"] for w in widgets}
        for edge in pg.get("edges", []):
            rendered.add(edge["id"])
            source = source_edges.get(edge["id"])
            if source is None or any(edge.get(k) != source.get(k) for k in ("from", "to", "kind")):
                add("edge_consistency", path, "场景连线与原连接的端点或类型不一致")
            if edge["from"] not in local_devices or edge["to"] not in local_devices:
                add("edge_endpoint", path, "连线端点没有对应图元")
        for group in pg.get("groups", []):
            for did in group["devices"]:
                visible.add(did)
                if did not in dids:
                    add("group_device", path, f"分组引用不存在的设备：{did}")
                pts = [p for p in points if p["deviceId"] == did]
                if pts:
                    consumed.add(next((p for p in pts if p["tag"] in ("ONLINE", "RUN")), pts[0])["id"])
        for ref in pg.get("kpis", []) + pg.get("series", []):
            pid = ref.get("pointId")
            if pid not in pids:
                add("dangling_binding", path, f"KPI 或曲线引用不存在的点位：{pid}")
            consumed.add(pid)
        if pg.get("cycles"):
            add("cycle_review", path, "存在回路连接，布局断环不等于工程允许断开，请人工核对", "warning")
    for p in points:
        if p["deviceId"] not in dids:
            add("point_device", p["id"], "点位所属设备不存在")
        if not all(finite(p.get(k)) for k in ("min", "max", "init")) or p["min"] >= p["max"]:
            add("point_range", p["id"], "点位量程或初始值无效")
        elif not p["min"] <= p["init"] <= p["max"]:
            add("point_init", p["id"], "初始值超出量程")
        for k in ("alarmLow", "alarmHigh"):
            if p.get(k) is not None and (not finite(p[k]) or not p["min"] <= p[k] <= p["max"]):
                add("alarm_range", p["id"], "告警阈值超出量程")
        if p.get("alarmLow") is not None and p.get("alarmHigh") is not None and p["alarmLow"] >= p["alarmHigh"]:
            add("alarm_order", p["id"], "告警上下限倒置")
        if p["kind"] == "measure":
            for key, typ in (("alarmLow", "low"), ("alarmHigh", "high")):
                if p.get(key) is not None and not any(a.get("pointId") == p["id"] and a.get("type") == typ and a.get("threshold") == p[key] for a in project.get("alarms", [])):
                    add("missing_alarm", p["id"], "点位已配置阈值，但缺少对应告警规则")
    for a in project.get("alarms", []):
        p = by_point.get(a["pointId"])
        if not p or not finite(a.get("threshold")) or a["type"] not in ("high", "low"):
            add("alarm_reference", "alarms", "告警引用或阈值无效")
        elif p.get("alarmHigh" if a["type"] == "high" else "alarmLow") != a["threshold"]:
            add("alarm_consistency", a["id"], "告警规则与点位阈值不一致")
        consumed.add(a["pointId"])
    for c in project["connections"]:
        if c["from"] not in dids or c["to"] not in dids:
            add("connection_reference", c["id"], "连接引用不存在的设备")
        if c["kind"] != "signal" and c["id"] not in rendered:
            add("unmapped_connection", c["id"], "电气或工艺连接未绘制")
    for did in sorted(dids - visible):
        add("device_missing", did, "设备未出现在页面中")
    for pid in sorted(pids - consumed):
        add("unbound_point", pid, "点位没有可访问的显示或告警入口", "warning")
    for warning in project.get("warnings", []):
        add("generation_warning", "inputs", warning, "warning")
    thresholds = requirement_thresholds(project)
    for row in thresholds:
        if row["status"] == "needs_review":
            add("requirement_threshold", "requirement", "需求中的显式阈值尚未匹配，或与配置不一致：" + row["text"] + "；请核对对象、单位与比较含义", "warning")
    result = _result(issues)
    result.update(version=VERSION, metrics={"devices": len(dids), "points": len(pids), "pages": len(page_ids),
                  "accessiblePoints": len(consumed & pids), "renderedConnections": len(rendered)},
                  requirementThresholds=thresholds,
                  note="独立结构检查及显式阈值对照，不含真实设备、真实模型效果、完整语义需求符合性和网络可达性验收；警告须人工复核。")
    return result


def configuration(p):
    return {k: p.get(k) for k in ("title", "industry", "requirement", "devices", "connections", "points", "pages", "alarms", "runtime")}


def changes(before, after):
    out = []
    for key in ("title", "industry", "requirement"):
        if before.get(key) != after.get(key):
            out.append(dict(path=key, action="修改", before=before.get(key), after=after.get(key)))
    for key in ("devices", "connections", "points", "pages", "alarms"):
        # Connection IDs are positional in the old compiler: compare semantic keys.
        def indexed(rows):
            return {(f"{r['from']}→{r['to']}:{r['kind']}" if key == "connections" else r["id"]): ({k: v for k, v in r.items() if k != "id"} if key == "connections" else r) for r in rows}
        old, new = indexed(before.get(key, [])), indexed(after.get(key, []))
        for ident in sorted(old.keys() | new.keys()):
            a, b = old.get(ident), new.get(ident)
            if a != b:
                out.append(dict(path=key + "." + ident, action="新增" if a is None else "删除" if b is None else "修改", before=a, after=b))
    return {"count": len(out), "items": out, "note": "按稳定对象标识比较工程配置；不计运行读数、时间戳与生成耗时。"}


def apply_overrides(project, overrides):
    if not isinstance(overrides, dict) or set(overrides) - {"pages", "bindings", "points"}:
        raise ValueError("人工修正仅支持 pages、bindings 和 points")
    for row in overrides.get("pages", []):
        if not isinstance(row, dict) or set(row) - {"id", "name"}:
            raise ValueError("页面修正仅支持 id、name")
        pg = next((p for p in project["pages"] if p["id"] == row.get("id")), None)
        name = row.get("name", "")
        if pg is None or not isinstance(name, str) or not 1 <= len(name.strip()) <= 24:
            raise ValueError("页面不存在或名称超长（1—24 字）")
        pg["name"] = name.strip()
    pids = {p["id"] for p in project["points"]}
    for row in overrides.get("bindings", []):
        if not isinstance(row, dict) or set(row) - {"pageId", "widgetId", "pointId"}:
            raise ValueError("绑定修正仅支持 pageId、widgetId、pointId")
        pg = next((p for p in project["pages"] if p["id"] == row.get("pageId")), {})
        w = next((w for w in pg.get("widgets", []) if w["id"] == row.get("widgetId")), None)
        if w is None or row.get("pointId") not in pids:
            raise ValueError("绑定修正引用了不存在的图元或点位")
        w["primaryPointId"] = row["pointId"]
    point_overrides = overrides.get("points", [])
    if not isinstance(point_overrides, list):
        raise ValueError("点位修正必须是数组")
    for row in point_overrides:
        if not isinstance(row, dict) or set(row) - {"id", "alarmLow", "alarmHigh"}:
            raise ValueError("点位修正仅支持 id、alarmLow、alarmHigh")
        point = next((p for p in project["points"] if p["id"] == row.get("id")), None)
        if point is None or point.get("kind") != "measure":
            raise ValueError("告警修正点位不存在或不是测量量")
        low, high = row.get("alarmLow"), row.get("alarmHigh")
        for key, value in (("alarmLow", low), ("alarmHigh", high)):
            if value is not None and not finite(value):
                raise ValueError(point["id"] + " 的 " + key + " 必须是有限数值或 null")
            if value is not None and not point["min"] <= float(value) <= point["max"]:
                raise ValueError(point["id"] + " 的告警阈值超出量程")
            point[key] = None if value is None else float(value)
        if point.get("alarmLow") is not None and point.get("alarmHigh") is not None and point["alarmLow"] >= point["alarmHigh"]:
            raise ValueError(point["id"] + " 的告警下限必须小于上限")
        raw = next((p for p in project.get("rawInputs", {}).get("points", [])
                    if p.get("deviceId") == point["deviceId"] and p.get("tag") == point["tag"]), None)
        if raw is not None:
            raw["alarmLow"], raw["alarmHigh"] = point.get("alarmLow"), point.get("alarmHigh")
    if point_overrides:
        from . import engine
        project["alarms"] = engine._make_alarm_defs(project["points"])
    return project


def impact_analysis(before_input, after_input, before_project, after_project, mode="offline"):
    """Identify affected objects for controlled incremental merges.

    The compiler may still calculate a candidate for validation; only affected
    pages are merged into the new revision. AI mode conservatively affects all
    pages because semantic suggestions can rename or reselect any page.
    """
    # Raw point rows normally have deviceId+tag rather than id. Normalize both
    # sides first so stable semantic IDs are used and no raw row is discarded.
    from . import engine
    before_full = engine.normalize_inputs(before_input)
    after_full = engine.normalize_inputs(after_input)
    before = {key: before_full.get(key, []) for key in TABLES}
    after = {key: after_full.get(key, []) for key in TABLES}
    diff = changes(before, after)
    page_ids = {p["id"] for p in after_project.get("pages", [])}
    affected, reasons = set(), []
    requirement_changed = any(before_input.get(k) != after_input.get(k) for k in ("name", "industry", "requirement"))
    if mode != "offline" or requirement_changed:
        affected = set(page_ids)
        reasons.append("需求或 AI 语义路径变化，全部页面纳入复核")
    for item in diff["items"]:
        section, ident = item["path"].split(".", 1)
        reasons.append(item["path"])
        affected.add("overview")
        if section == "points":
            affected.add("trend")
            old_row, new_row = item.get("before") or {}, item.get("after") or {}
            changed_fields = {key for key in set(old_row) | set(new_row)
                              if key != "id" and old_row.get(key) != new_row.get(key)}
            # Threshold-only changes do not alter a scene's appearance. Names,
            # units, ranges, types, owners and tags can affect the scene itself
            # or its inspector, so every scene must be regenerated.
            if not changed_fields <= {"alarmLow", "alarmHigh"}:
                affected.update(p["id"] for p in after_project.get("pages", []) if p.get("kind") == "scene")
        if section == "connections":
            affected.update(pid for pid in ("electrical", "process") if pid in page_ids)
        if section == "devices":
            rows = [row for row in (item.get("before"), item.get("after")) if isinstance(row, dict)]
            categories = {row.get("category") for row in rows}
            if "process" in categories:
                affected.add("process")
            if categories - {"process"}:
                affected.add("electrical")
    affected &= page_ids
    return {"count": diff["count"], "items": diff["items"], "affectedPages": sorted(affected),
            "unaffectedPages": sorted(page_ids - affected), "reasons": reasons[:80],
            "note": "候选工程仍执行完整校验；合并新版本时仅替换受影响页面，未受影响页面保留原配置。"}


def merge_incremental(current, candidate, impact):
    affected = set(impact.get("affectedPages", []))
    current_pages = {p["id"]: p for p in current.get("pages", [])}
    candidate["pages"] = [copy.deepcopy(current_pages.get(p["id"], p)) if p["id"] not in affected else p
                          for p in candidate.get("pages", [])]
    candidate["lastImpact"] = copy.deepcopy(impact)
    return candidate


ALIASES = {"设备编号": "id", "设备名称": "name", "设备类型": "type", "所属设备": "deviceId", "点位标签": "tag", "点位名称": "name", "点位类型": "kind", "单位": "unit", "量程下限": "min", "量程上限": "max", "初始值": "init", "告警下限": "alarmLow", "告警上限": "alarmHigh", "可写": "writable", "起点": "from", "终点": "to", "连接类型": "kind", "说明": "label"}
FIELDS = {"devices": {"id", "name", "type"}, "connections": {"from", "to", "kind", "label"}, "points": {"deviceId", "tag", "name", "kind", "unit", "min", "max", "init", "alarmLow", "alarmHigh", "writable"}}


def import_csv(table, text):
    if table not in TABLES or not isinstance(text, str) or len(text) > 2_000_000:
        raise ValueError("请选择有效表类型，CSV 不超过 2MB")
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    try:
        headers = [ALIASES.get(h.strip(), h.strip()) for h in next(reader)]
    except StopIteration:
        raise ValueError("CSV 为空")
    if len(headers) != len(set(headers)) or not headers or set(headers) - FIELDS[table]:
        raise ValueError("CSV 存在重复或未知列，请使用提供的模板")
    required = {"devices": {"id", "name", "type"}, "connections": {"from", "to", "kind"}, "points": {"deviceId", "tag", "name", "kind"}}[table]
    if not required <= set(headers):
        raise ValueError("缺少必填列：" + ", ".join(sorted(required - set(headers))))
    rows = []
    for n, values in enumerate(reader, 2):
        if not any(v.strip() for v in values):
            continue
        if len(values) != len(headers):
            raise ValueError(f"CSV 第 {n} 行列数不一致")
        row = {k: v.strip() for k, v in zip(headers, values) if v.strip()}
        for key in ("min", "max", "init", "alarmLow", "alarmHigh"):
            if key in row:
                if not finite(row[key]):
                    raise ValueError(f"CSV 第 {n} 行 {key} 不是有限数值")
                row[key] = float(row[key])
        if "writable" in row:
            if row["writable"].lower() not in ("true", "false", "1", "0", "是", "否"):
                raise ValueError(f"CSV 第 {n} 行 writable 须为 true / false")
            row["writable"] = row["writable"].lower() in ("true", "1", "是")
        rows.append(row)
        if len(rows) > {"devices": 200, "connections": 1000, "points": 2000}[table]:
            raise ValueError("CSV 行数超过本地演示版限制")
    return rows
