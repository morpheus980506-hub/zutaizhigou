"""Persistent experiment evidence with separate automatic and human-supplied data.

Automatic comparison results are append-only through the UI. Manual metrics stay
null until entered, and aggregate statistics include confirmed records only.
These are software runs, not automatic evidence of field tests or blind tests.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import threading
import uuid
from datetime import datetime

from . import ai, assurance, workflow

GROUPS = ("baseline", "enhanced", "pureModel")
GROUP_LABELS = {"baseline": "离线规则", "enhanced": "模型增强", "pureModel": "纯模型"}
COUNT_FIELDS = ("correctBindings", "totalBindings", "detectedFaults", "injectedFaults", "manualCorrections")
DECIMAL_FIELDS = ("reviewMinutes",)
_LOCK = threading.RLock()


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read(path):
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list):
        raise ValueError("实验记录存储格式无效")
    return data


def _write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def _empty_group():
    return {key: None for key in COUNT_FIELDS + DECIMAL_FIELDS}


def _group_condition(key, row):
    row = row if isinstance(row, dict) else {}
    telemetry = row.get("telemetry") if isinstance(row.get("telemetry"), dict) else {}
    completed = row.get("generationCompleted") is True
    if key == "baseline":
        actual_mode = "offline" if completed else "not_completed"
    elif key == "pureModel":
        actual_mode = "pureModel" if completed else "not_completed"
    else:
        actual_mode = (row.get("engine") or {}).get("mode", "offline") if completed else "not_completed"
    fallback = key == "enhanced" and completed and actual_mode != "ai"
    attempts = telemetry.get("requestAttempts", 0)
    retries = telemetry.get("retryCount", 0)
    return {
        "requestedPath": GROUP_LABELS[key], "actualMode": actual_mode,
        "startedAt": row.get("startedAt"), "finishedAt": row.get("finishedAt"),
        "requestAttempts": attempts if type(attempts) is int and attempts >= 0 else 0,
        "retryCount": retries if type(retries) is int and retries >= 0 else 0,
        "ruleFallback": fallback,
        "fallbackReason": (row.get("note", "") if fallback else ""),
        "failureReason": str(row.get("error", ""))[:300],
        "interfaceSuccess": telemetry.get("success") if telemetry else None,
        "mockAttribution": "not_applicable" if key == "baseline" else "pending_human_confirmation",
    }


def _condition_snapshot(project, comparison, interface, software_version):
    if project.get("rawInputs") or project.get("inputs"):
        inp = workflow.raw_input(project)
        configuration_fingerprint = project.get("configurationFingerprint") or assurance.fingerprint(assurance.configuration(project))
    else:
        # Compatibility for minimal historical/unit-test records.
        inp = {"name": project.get("title", ""), "industry": project.get("industry", ""),
               "requirement": project.get("requirement", ""), "devices": [], "connections": [], "points": []}
        configuration_fingerprint = project.get("configurationFingerprint", "")
    return {
        "schemaVersion": "1.0", "capturedAt": _now(),
        "softwareVersion": software_version, "rulesVersion": assurance.VERSION,
        "case": {"caseId": project["id"], "projectRevision": project.get("revision", 1),
                 "inputFingerprint": comparison.get("inputFingerprint") or assurance.fingerprint(inp),
                 "configurationFingerprint": configuration_fingerprint},
        "model": {"configured": bool(interface.get("configured")), "label": interface.get("label", ""),
                  "provider": interface.get("provider") or interface.get("baseUrl", ""),
                  "model": interface.get("model", ""), "protocol": interface.get("mode", "")},
        "generationParameters": comparison.get("generationParameters") or ai.generation_parameters(),
        "promptTemplates": ai.prompt_metadata(),
        "groups": {key: _group_condition(key, comparison.get(key)) for key in GROUPS},
        "attributionNote": "离线规则由程序路径确定；模型接口究竟为真实云端、本地模型或 Mock，须由实验人员在环境字段中如实确认，程序不自动推断。",
        "sensitiveFieldsExcluded": ["API Key", "Authorization", "完整接口地址"],
    }


def create(project, comparison, interface, software_version, path):
    """Persist actual compare output. No metric or real-world claim is invented."""
    if not isinstance(comparison, dict):
        raise ValueError("对照结果必须是对象")
    status = comparison.get("interface") or (interface if isinstance(interface, dict) else {})
    record = {
        "id": "exp_" + uuid.uuid4().hex[:12],
        "projectId": project["id"],
        "projectTitle": project.get("title", ""),
        "projectRevision": project.get("revision", 1),
        "createdAt": _now(),
        "updatedAt": None,
        "softwareVersion": software_version,
        "status": "pending_confirmation",
        "evidenceScope": "程序实际运行产生的软件实验记录；不自动等同于真实云端模型、现场设备实测或独立盲测。",
        "interface": {
            "configured": bool(status.get("configured")),
            "mode": status.get("mode", ""),
            "label": status.get("label", ""),
            "model": status.get("model", ""),
            "provider": status.get("provider") or status.get("baseUrl", ""),
        },
        "conditionSnapshot": _condition_snapshot(project, comparison, status, software_version),
        "comparison": comparison,
        "manual": {
            "tester": "", "testDate": "", "environment": "", "codeVersion": "",
            "blindTest": None, "manualBaselineMinutes": None, "notes": "",
            "groups": {key: _empty_group() for key in GROUPS},
        },
        "confirmation": {"confirmed": False, "acknowledged": False, "confirmedAt": None},
    }
    with _LOCK:
        records = _read(path)
        records.append(record)
        _write(path, records)
    return record


def _text(value, label, maximum, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(label + "必须是文本")
    value = value.strip()
    if required and not value:
        raise ValueError("请填写" + label)
    if len(value) > maximum:
        raise ValueError(label + "不能超过 " + str(maximum) + " 个字符")
    return value


def _number(value, label, integer=False, maximum=1000000000):
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(label + "必须是非负有效数值")
    if value < 0 or value > maximum or (integer and not float(value).is_integer()):
        raise ValueError(label + ("必须是非负整数" if integer else "必须是非负有效数值"))
    return int(value) if integer else float(value)


def update(record_id, payload, path):
    """Update only human fields; comparison and interface evidence stay unchanged."""
    if not isinstance(payload, dict):
        raise ValueError("请求必须是对象")
    with _LOCK:
        records = _read(path)
        record = next((row for row in records if row.get("id") == record_id), None)
        if record is None:
            raise KeyError("实验记录不存在")
        source = payload.get("manual", {})
        if not isinstance(source, dict):
            raise ValueError("manual 必须是对象")
        old = record["manual"]
        manual = {
            "tester": _text(source.get("tester", old["tester"]), "实验人员", 40),
            "testDate": _text(source.get("testDate", old["testDate"]), "实验日期", 10),
            "environment": _text(source.get("environment", old["environment"]), "实验环境", 300),
            "codeVersion": _text(source.get("codeVersion", old["codeVersion"]), "代码版本或哈希", 120),
            "blindTest": source.get("blindTest", old["blindTest"]),
            "manualBaselineMinutes": _number(source.get("manualBaselineMinutes", old["manualBaselineMinutes"]), "人工组态基线耗时", maximum=1000000),
            "notes": _text(source.get("notes", old["notes"]), "实验备注", 2000),
            "groups": {},
        }
        if manual["testDate"]:
            try:
                datetime.strptime(manual["testDate"], "%Y-%m-%d")
            except ValueError as exc:
                raise ValueError("实验日期格式应为 YYYY-MM-DD") from exc
        if manual["blindTest"] is not None and type(manual["blindTest"]) is not bool:
            raise ValueError("盲测属性只能是待确认、是或否")
        if manual["blindTest"] is True and not manual["codeVersion"]:
            raise ValueError("标记为盲测时必须填写冻结的代码版本或哈希")
        groups = source.get("groups", {})
        if not isinstance(groups, dict):
            raise ValueError("分组人工指标必须是对象")
        for key in GROUPS:
            incoming = groups.get(key, old["groups"][key])
            if not isinstance(incoming, dict):
                raise ValueError("分组指标必须是对象")
            values = old["groups"][key]
            row = {field: _number(incoming.get(field, values[field]), GROUP_LABELS[key] + field, integer=field in COUNT_FIELDS)
                   for field in COUNT_FIELDS + DECIMAL_FIELDS}
            if row["totalBindings"] is None and row["correctBindings"] is not None:
                raise ValueError(GROUP_LABELS[key] + "：填写正确绑定数前须填写标准绑定总数")
            if row["totalBindings"] is not None and row["correctBindings"] is not None and row["correctBindings"] > row["totalBindings"]:
                raise ValueError(GROUP_LABELS[key] + "：正确绑定数不能大于标准绑定总数")
            if row["injectedFaults"] is None and row["detectedFaults"] is not None:
                raise ValueError(GROUP_LABELS[key] + "：填写检出故障数前须填写注入故障总数")
            if row["injectedFaults"] is not None and row["detectedFaults"] is not None and row["detectedFaults"] > row["injectedFaults"]:
                raise ValueError(GROUP_LABELS[key] + "：检出故障数不能大于注入故障总数")
            manual["groups"][key] = row
        confirm = payload.get("confirm", False)
        acknowledged = payload.get("acknowledged", False)
        if type(confirm) is not bool or type(acknowledged) is not bool:
            raise ValueError("确认与声明字段必须为布尔值")
        if confirm:
            for field, label in (("tester", "实验人员"), ("testDate", "实验日期"), ("environment", "实验环境")):
                if not manual[field]:
                    raise ValueError("确认记录前请填写" + label)
            if not acknowledged:
                raise ValueError("确认记录前须勾选实验真实性声明")
        record["manual"] = manual
        record["status"] = "confirmed" if confirm else "pending_confirmation"
        record["confirmation"] = {"confirmed": confirm, "acknowledged": acknowledged, "confirmedAt": _now() if confirm else None}
        record["updatedAt"] = _now()
        _write(path, records)
        return record


def _ratio(part, total):
    return round(part / total * 100, 2) if total else None


def summarize(records):
    confirmed = [row for row in records if row.get("status") == "confirmed"]
    groups = {}
    for key in GROUPS:
        selected = [row for row in confirmed if isinstance((row.get("comparison") or {}).get(key), dict)]
        successes = sum(1 for row in selected if row["comparison"][key].get("firstGenerationSuccess") is True)
        correct = total = detected = injected = corrections = 0
        review_minutes = []
        for record in selected:
            manual = record["manual"]["groups"][key]
            if manual["totalBindings"] is not None and manual["correctBindings"] is not None:
                total += manual["totalBindings"]
                correct += manual["correctBindings"]
            if manual["injectedFaults"] is not None and manual["detectedFaults"] is not None:
                injected += manual["injectedFaults"]
                detected += manual["detectedFaults"]
            if manual["manualCorrections"] is not None:
                corrections += manual["manualCorrections"]
            if manual["reviewMinutes"] is not None:
                review_minutes.append(manual["reviewMinutes"])
        groups[key] = {
            "runs": len(selected), "firstPassCount": successes,
            "firstPassRate": _ratio(successes, len(selected)),
            "correctBindings": correct, "totalBindings": total,
            "manualBindingAccuracy": _ratio(correct, total),
            "detectedFaults": detected, "injectedFaults": injected,
            "faultDetectionRate": _ratio(detected, injected),
            "manualCorrections": corrections,
            "averageReviewMinutes": round(sum(review_minutes) / len(review_minutes), 2) if review_minutes else None,
        }
    return {
        "totalRecords": len(records), "confirmedRecords": len(confirmed),
        "pendingRecords": len(records) - len(confirmed), "groups": groups,
        "note": "汇总仅使用已确认记录；首次通过率只描述本批记录，不代表泛化能力。准确率与故障检出率仅统计人工录入完整分子、分母的记录。",
    }


def listing(path):
    with _LOCK:
        records = list(reversed(_read(path)))
    return {"records": records, "summary": summarize(records)}


def export_csv(path):
    """Tabular export; no credentials, request bodies, or raw model responses."""
    records = list(reversed(_read(path)))
    output = io.StringIO()
    fields = ["记录编号", "工程编号", "工程名称", "运行时间", "状态", "软件版本", "规则库版本", "接口标签", "接口主体", "模型名",
              "案例编号", "输入指纹", "实验人员", "实验日期", "实验环境", "盲测属性", "代码版本或哈希", "实验组", "组开始时间",
              "实际执行模式", "请求次数", "重试次数", "本地规则回退", "提示词版本", "生成参数", "失败原因", "Mock属性确认",
              "程序首次通过", "耗时ms", "结构错误", "总Token", "估算费用", "人工正确绑定数", "标准绑定总数", "人工绑定准确率%",
              "检出故障数", "注入故障总数", "故障检出率%", "人工修正次数", "复核耗时分钟", "人工组态基线分钟", "备注"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for record in records:
        manual = record["manual"]
        snapshot = record.get("conditionSnapshot") or {}
        case = snapshot.get("case") or {}
        prompts = snapshot.get("promptTemplates") or {}
        for key in GROUPS:
            auto = record["comparison"].get(key) or {}
            condition = (snapshot.get("groups") or {}).get(key) or {}
            prompt = prompts.get("semantic" if key == "enhanced" else key, {}) if key != "baseline" else {}
            usage = (auto.get("telemetry") or {}).get("usage") or {}
            human = manual["groups"][key]
            binding = _ratio(human["correctBindings"], human["totalBindings"]) if human["totalBindings"] is not None and human["correctBindings"] is not None else None
            detection = _ratio(human["detectedFaults"], human["injectedFaults"]) if human["injectedFaults"] is not None and human["detectedFaults"] is not None else None
            row = {
                "记录编号": record["id"], "工程编号": record["projectId"], "工程名称": record["projectTitle"],
                "运行时间": record["createdAt"], "状态": record["status"], "软件版本": record["softwareVersion"],
                "规则库版本": snapshot.get("rulesVersion", ""),
                "接口标签": record["interface"].get("label", ""), "接口主体": record["interface"].get("provider", ""),
                "模型名": record["interface"].get("model", ""), "案例编号": case.get("caseId", ""),
                "输入指纹": case.get("inputFingerprint", ""),
                "实验人员": manual["tester"], "实验日期": manual["testDate"], "实验环境": manual["environment"],
                "盲测属性": "待确认" if manual["blindTest"] is None else ("是" if manual["blindTest"] else "否"),
                "代码版本或哈希": manual["codeVersion"], "实验组": GROUP_LABELS[key],
                "组开始时间": condition.get("startedAt", ""), "实际执行模式": condition.get("actualMode", ""),
                "请求次数": condition.get("requestAttempts", ""), "重试次数": condition.get("retryCount", ""),
                "本地规则回退": condition.get("ruleFallback", ""), "提示词版本": prompt.get("version", ""),
                "生成参数": json.dumps(snapshot.get("generationParameters", {}), ensure_ascii=False, separators=(",", ":")) if snapshot else "",
                "失败原因": condition.get("failureReason", ""), "Mock属性确认": condition.get("mockAttribution", ""),
                "程序首次通过": auto.get("firstGenerationSuccess"), "耗时ms": auto.get("totalMs"),
                "结构错误": auto.get("structureErrors"), "总Token": usage.get("total_tokens"),
                "估算费用": auto.get("estimatedCost"), "人工正确绑定数": human["correctBindings"],
                "标准绑定总数": human["totalBindings"], "人工绑定准确率%": binding,
                "检出故障数": human["detectedFaults"], "注入故障总数": human["injectedFaults"],
                "故障检出率%": detection, "人工修正次数": human["manualCorrections"],
                "复核耗时分钟": human["reviewMinutes"], "人工组态基线分钟": manual["manualBaselineMinutes"],
                "备注": manual["notes"],
            }
            writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(('=', '+', '-', '@', '\t', '\r', '\n')) else v for k, v in row.items()})
    return ("\ufeff" + output.getvalue()).encode("utf-8")
