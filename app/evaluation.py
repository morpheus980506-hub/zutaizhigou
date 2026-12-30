"""Same-input, three-path experiment records.

The pure-model result is assessed in memory and is never persisted as an
operable project. A single run is an observation, not a success-rate estimate.
"""
from __future__ import annotations

import copy
import json
import math
import time
from datetime import datetime

from . import ai, assurance, engine


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _issue(path, message):
    return {"path": path, "message": message}


def assess_pure_model(draft, source=None):
    """Conservative reference/schema checks for an un-normalized model draft.

    This deliberately does not call the rule compiler to repair the result.
    It is not comparable to the full rule-engine audit and makes no claim about
    visual quality or complete natural-language compliance.
    """
    issues = []
    if not isinstance(draft, dict):
        return {"ok": False, "issues": [_issue("$", "结果不是 JSON 对象")], "bindingChecks": 0,
                "validBindings": 0, "bindingAccuracy": None}
    for key in ("name", "industry", "requirement"):
        if not isinstance(draft.get(key), str) or not draft.get(key, "").strip():
            issues.append(_issue(key, "必须是非空文本"))
    for key in ("devices", "connections", "points", "pages", "alarms"):
        if not isinstance(draft.get(key), list):
            issues.append(_issue(key, "必须是数组"))
    if issues:
        return {"ok": False, "issues": issues, "bindingChecks": 0, "validBindings": 0, "bindingAccuracy": None}

    for key in ('devices', 'points', 'pages'):
        if not draft[key]:
            issues.append(_issue(key, "工程必须包含设备、点位及页面"))
    if source is not None:
        expected = engine.normalize_inputs(source)
        for key in ('devices', 'points'):
            actual_ids = [row.get('id') if key == 'devices' else str(row.get('deviceId', '')) + '.' + str(row.get('tag', '')).upper()
                          for row in draft[key] if isinstance(row, dict)]
            expected_ids = {row['id'] for row in expected[key]}
            if any(not isinstance(value, str) for value in actual_ids) or len(actual_ids) != len(set(v for v in actual_ids if isinstance(v, str))) or set(v for v in actual_ids if isinstance(v, str)) != expected_ids:
                issues.append(_issue(key, "设备与点位标识必须完整保留原输入，不得新增、遗漏或重复"))
    # Invalid model values should produce a failed assessment, not crash the run.
    for key in ('devices', 'points', 'pages', 'alarms'):
        for row in draft[key]:
            if not isinstance(row, dict) or any(row.get(field) is not None and not isinstance(row[field], str) for field in ('id', 'deviceId', 'tag', 'pointId')):
                issues.append(_issue(key, "条目及标识类型无效"))
    if issues:
        return {"ok": False, "issues": issues, "bindingChecks": 0, "validBindings": 0, "bindingAccuracy": None}

    devices = [r for r in draft["devices"] if isinstance(r, dict)]
    points = [r for r in draft["points"] if isinstance(r, dict)]
    pages = [r for r in draft["pages"] if isinstance(r, dict)]
    alarms = [r for r in draft["alarms"] if isinstance(r, dict)]
    if len(devices) != len(draft["devices"]) or len(points) != len(draft["points"]):
        issues.append(_issue("devices/points", "设备与点位条目必须是对象"))
    if len(pages) != len(draft["pages"]) or len(alarms) != len(draft["alarms"]):
        issues.append(_issue("pages/alarms", "页面与告警条目必须是对象"))

    device_ids = {r.get("id", r.get("deviceId")) for r in devices}
    device_ids.discard(None)
    point_ids = set()
    for n, row in enumerate(points):
        did, tag = row.get("deviceId"), row.get("tag")
        if not isinstance(did, str) or not isinstance(tag, str) or not tag:
            issues.append(_issue(f"points[{n}]", "点位必须保留 deviceId 与 tag"))
            continue
        pid = did + "." + tag.upper()
        point_ids.add(pid)
        if did not in device_ids:
            issues.append(_issue(f"points[{n}].deviceId", "点位引用了不存在的设备"))
        if row.get("id") not in (None, pid):
            issues.append(_issue(f"points[{n}].id", "点位 id 与 deviceId.tag 不一致"))
        if str(row.get("kind", "")).lower() in ("measure", "测量", "模拟量", "ai"):
            for key in ("min", "max", "alarmLow", "alarmHigh"):
                value = row.get(key)
                if value is not None and not assurance.finite(value):
                    issues.append(_issue(f"points[{n}].{key}", "必须是有限数值或 null"))
            if assurance.finite(row.get("min")) and assurance.finite(row.get("max")):
                lo, hi = float(row["min"]), float(row["max"])
                if hi <= lo:
                    issues.append(_issue(f"points[{n}]", "量程上限必须大于下限"))
                for key in ("alarmLow", "alarmHigh"):
                    if assurance.finite(row.get(key)) and not lo <= float(row[key]) <= hi:
                        issues.append(_issue(f"points[{n}].{key}", "告警阈值超出量程"))

    def ref(value, path, allowed, label):
        if value not in allowed:
            issues.append(_issue(path, f"{label}引用不存在：{value}"))
            return False
        return True

    for n, row in enumerate(draft["connections"]):
        if not isinstance(row, dict):
            issues.append(_issue(f"connections[{n}]", "连接条目必须是对象"))
            continue
        ref(row.get("from"), f"connections[{n}].from", device_ids, "设备")
        ref(row.get("to"), f"connections[{n}].to", device_ids, "设备")
    page_ids = set()
    for n, page in enumerate(pages):
        base = f"pages[{n}]"
        pid = page.get("id")
        if not isinstance(pid, str) or not pid:
            issues.append(_issue(base + ".id", "页面必须有稳定 id"))
        elif pid in page_ids:
            issues.append(_issue(base + ".id", "页面 id 重复"))
        page_ids.add(pid)
        if not isinstance(page.get("name"), str) or not page.get("name", "").strip():
            issues.append(_issue(base + ".name", "页面名称不能为空"))
        for m, widget in enumerate(page.get("widgets", []) if isinstance(page.get("widgets", []), list) else []):
            if not isinstance(widget, dict):
                issues.append(_issue(f"{base}.widgets[{m}]", "图元必须是对象"))
                continue
            ref(widget.get("deviceId"), f"{base}.widgets[{m}].deviceId", device_ids, "设备")
            refs = list(widget.get("points", [])) if isinstance(widget.get("points", []), list) else []
            refs += list(widget.get("secondaryPointIds", [])) if isinstance(widget.get("secondaryPointIds", []), list) else []
            refs += [widget[k] for k in ("primaryPointId", "runPointId", "onlinePointId", "freqPointId") if widget.get(k)]
            for value in refs:
                ref(value, f"{base}.widgets[{m}]", point_ids, "点位")
        for group in ("kpis", "series"):
            rows = page.get(group, [])
            if not isinstance(rows, list):
                issues.append(_issue(base + "." + group, "必须是数组"))
                continue
            for m, row in enumerate(rows):
                value = row.get("pointId") if isinstance(row, dict) else row
                ref(value, f"{base}.{group}[{m}]", point_ids, "点位")
    for n, alarm in enumerate(alarms):
        ref(alarm.get("pointId"), f"alarms[{n}].pointId", point_ids, "点位")
    # Count valid references alongside the same checks without repairing data.
    valid = 0
    total = 0
    def count(value, allowed):
        nonlocal valid, total
        total += 1
        valid += value in allowed
    for row in draft["connections"]:
        if isinstance(row, dict):
            count(row.get("from"), device_ids); count(row.get("to"), device_ids)
    for page in pages:
        for widget in page.get("widgets", []) if isinstance(page.get("widgets", []), list) else []:
            if not isinstance(widget, dict):
                continue
            count(widget.get("deviceId"), device_ids)
            refs = list(widget.get("points", [])) if isinstance(widget.get("points", []), list) else []
            refs += list(widget.get("secondaryPointIds", [])) if isinstance(widget.get("secondaryPointIds", []), list) else []
            refs += [widget[k] for k in ("primaryPointId", "runPointId", "onlinePointId", "freqPointId") if widget.get(k)]
            for value in refs:
                count(value, point_ids)
        for group in ("kpis", "series"):
            for row in page.get(group, []) if isinstance(page.get(group, []), list) else []:
                count(row.get("pointId") if isinstance(row, dict) else row, point_ids)
    for alarm in alarms:
        count(alarm.get("pointId"), point_ids)
    return {"ok": not issues, "issues": issues, "bindingChecks": total, "validBindings": valid,
            "bindingAccuracy": round(valid / total, 4) if total else None,
            "note": "仅检查纯模型原始草稿的字段与引用；不经过规则修复，不与完整工程审计等同。"}


def _generated_metrics(project, started, telemetry=None, enhanced=False):
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    audit = project.get("audit") or assurance.audit(project)
    effective = project.get("engine", {}).get("mode", "offline")
    result = {
        "engine": project.get("engine", {}), "totalMs": elapsed,
        "generationCompleted": True,
        "firstGenerationSuccess": bool(audit.get("ok")) and (effective == "ai" if enhanced else True),
        "structureErrors": audit.get("errors"), "structureWarnings": audit.get("warnings"),
        "bindingAccuracy": (project.get("validation", {}).get("metrics", {}) or {}).get("pointBindingRate"),
        "bindingAccuracyUnit": "percent",
        "audit": audit, "telemetry": telemetry or {},
    }
    if enhanced and effective != "ai":
        result["note"] = "本次增强请求发生降级，不计为真实模型增强成功。"
    return result


def _failed(started, exc, telemetry=None):
    return {"generationCompleted": False, "firstGenerationSuccess": False,
            "totalMs": round((time.perf_counter() - started) * 1000, 2),
            "error": str(exc)[:300], "telemetry": telemetry or {}}


def _add_cost(row, price):
    usage = (row.get("telemetry") or {}).get("usage") or {}
    tokens = usage.get("total_tokens")
    if price is None:
        row["estimatedCost"] = None
        return
    row["costPer1kTokens"] = price
    row["estimatedCost"] = round(tokens / 1000 * price, 8) if isinstance(tokens, (int, float)) and not isinstance(tokens, bool) else None
    row["costNote"] = "按 total_tokens × 用户填写的每千 Token 综合单价估算；未返回 usage 时不估算。"


def compare_three(inp, cost_per_1k_tokens=None):
    """Run each path once with the same input; never save the pure-model draft."""
    cfg = copy.deepcopy(ai.get_config())
    if not cfg.get("configured"):
        raise ValueError("尚未配置模型接口；请先配置并测试接口")
    interface = ai.status(cfg)
    parameters = ai.generation_parameters(cfg)
    inp = copy.deepcopy(inp)
    price = cost_per_1k_tokens
    if price is not None:
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price < 0:
            raise ValueError("综合单价必须是非负有限数值")
        price = float(price)

    experiment_started_at = _now()
    baseline_started_at = _now()
    started = time.perf_counter()
    try:
        baseline_project = engine.generate(inp, mode="offline", model_config=cfg)
        baseline = _generated_metrics(baseline_project, started)
    except Exception as exc:
        baseline_project, baseline = None, _failed(started, exc)
    baseline["startedAt"], baseline["finishedAt"] = baseline_started_at, _now()

    enhanced_telemetry = {}
    enhanced_started_at = _now()
    started = time.perf_counter()
    try:
        enhanced_project = engine.generate(inp, mode="auto", telemetry=enhanced_telemetry, model_config=cfg)
        enhanced = _generated_metrics(enhanced_project, started, enhanced_telemetry, enhanced=True)
    except Exception as exc:
        enhanced_project, enhanced = None, _failed(started, exc, enhanced_telemetry)
    enhanced["startedAt"], enhanced["finishedAt"] = enhanced_started_at, _now()
    _add_cost(enhanced, price)

    pure_telemetry = {}
    pure_started_at = _now()
    started = time.perf_counter()
    try:
        pure_input = {k: inp.get(k, "" if k in ("name", "industry", "requirement") else [])
                      for k in ("name", "industry", "requirement", "devices", "connections", "points")}
        draft = ai.request_pure_generation(pure_input, cfg=cfg, telemetry=pure_telemetry)
        pure_check = assess_pure_model(draft, source=inp)
        pure = {"generationCompleted": True, "firstGenerationSuccess": pure_check["ok"],
                "totalMs": round((time.perf_counter() - started) * 1000, 2),
                "structureErrors": len(pure_check["issues"]), "structureWarnings": 0,
                "bindingChecks": pure_check["bindingChecks"], "validBindings": pure_check["validBindings"],
                "bindingAccuracy": pure_check["bindingAccuracy"], "bindingAccuracyUnit": "ratio",
                "audit": pure_check, "telemetry": pure_telemetry,
                "outputBytes": len(json.dumps(draft, ensure_ascii=False).encode("utf-8")),
                "artifactRetained": False,
                "note": "原始纯模型草稿未保存为工程，未进入预览、发布、嵌入或控制链路。"}
    except Exception as exc:
        pure = _failed(started, exc, pure_telemetry)
        pure["artifactRetained"] = False
    pure["startedAt"], pure["finishedAt"] = pure_started_at, _now()
    _add_cost(pure, price)

    return {
        "interface": interface, "generationParameters": parameters,
        "startedAt": experiment_started_at, "finishedAt": _now(),
        "experiment": {"runsPerGroup": 1, "sameInput": True,
                       "groups": ["离线规则", "模型增强（规则基线+语义建议）", "纯模型生成（无规则基线）"],
                       "scope": "单次同输入对照；不是成功率、故障检出率或泛化能力的统计结论。"},
        "inputFingerprint": assurance.fingerprint(inp),
        "baseline": baseline, "enhanced": enhanced, "pureModel": pure,
        "diff": assurance.changes(baseline_project, enhanced_project) if baseline_project and enhanced_project else {"count": None, "items": [], "note": "至少一组未完成，无法比较配置。"},
        "costInput": {"costPer1kTokens": price, "basis": "输入/输出合计的综合单价，非厂商账单"},
        "note": "耗时为本机单次测量；Token 采用接口 usage；未提供单价或未返回 usage 时不估算费用。纯模型组仅做内存结构检查，不自动修复、不保存、不发布。",
    }
