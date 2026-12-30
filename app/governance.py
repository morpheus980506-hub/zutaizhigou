"""AI suggestion review and publication governance.

AI output may be inspected as an internal draft, but only a reviewed configuration
can be published or embedded. No identity or key material is stored here.
"""
from __future__ import annotations

import copy
from datetime import datetime

from . import assurance

TEXT_SUGGESTIONS = ("summary", "insights", "reuseNote")
STATUSES = {"accepted", "rejected", "modified"}


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fingerprint(project):
    return assurance.fingerprint(assurance.configuration(project))


def ensure(project):
    project.setdefault("review", {"status": "pending", "note": "生成草稿须人工复核"})
    project.setdefault("aiSuggestions", [])
    project.setdefault("publication", {"status": "draft", "note": "未复核工程仅供内部预览"})
    return project


def mark_draft(project, note="配置已变化，须重新人工复核"):
    ensure(project)
    project["publication"] = {"status": "draft", "note": note}
    return project


def prepare_ai(project, baseline):
    """Attach stable before/after records without changing the generated draft."""
    ensure(project)
    rows = assurance.changes(baseline, project)["items"]
    for key in TEXT_SUGGESTIONS:
        if baseline.get(key) != project.get(key):
            rows.append({"path": key, "action": "修改" if baseline.get(key) is not None else "新增",
                         "before": copy.deepcopy(baseline.get(key)), "after": copy.deepcopy(project.get(key))})
    project["aiSuggestions"] = [dict(id=f"ais_{n:03d}", status="pending", reason="", **row)
                                for n, row in enumerate(rows, 1)]
    project["aiReview"] = {"pending": len(rows), "accepted": 0, "rejected": 0, "modified": 0,
                           "note": "AI 结果当前为内部草稿；逐项处理后再进行版本复核"}
    return mark_draft(project)


def pending_count(project):
    return sum(1 for row in project.get("aiSuggestions", []) if row.get("status") == "pending")


def _same_row(row, key, ident):
    if key == "connections":
        return f"{row.get('from')}→{row.get('to')}:{row.get('kind')}" == ident
    return row.get("id") == ident


def _set_value(project, path, value):
    if "." not in path:
        if value is None:
            project.pop(path, None)
        else:
            project[path] = copy.deepcopy(value)
        return
    key, ident = path.split(".", 1)
    if key not in ("devices", "connections", "points", "pages", "alarms"):
        raise ValueError("不支持的 AI 建议路径：" + path)
    rows = project.setdefault(key, [])
    index = next((n for n, row in enumerate(rows) if isinstance(row, dict) and _same_row(row, key, ident)), None)
    if value is None:
        if index is not None:
            rows.pop(index)
        return
    if not isinstance(value, dict):
        raise ValueError(path + " 的修正值必须是对象")
    if key != "connections" and value.get("id") != ident:
        raise ValueError(path + " 的修正值不得改变对象 ID")
    if key == "connections" and f"{value.get('from')}→{value.get('to')}:{value.get('kind')}" != ident:
        raise ValueError(path + " 的修正值不得改变连接标识")
    if index is None:
        rows.append(copy.deepcopy(value)
        )
    else:
        rows[index] = copy.deepcopy(value)


def apply_decisions(project, decisions, reviewer, note=""):
    """Apply one batch of human decisions and return a new candidate project."""
    ensure(project)
    suggestions = project.get("aiSuggestions") or []
    if not suggestions:
        raise ValueError("当前版本没有需要处理的 AI 建议")
    if pending_count(project) == 0:
        raise ValueError("本批 AI 建议已处理，不能重复应用")
    if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 40:
        raise ValueError("请填写 AI 建议处理人（1—40 字）")
    if not isinstance(decisions, list):
        raise ValueError("decisions 必须是数组")
    mapping = {}
    for row in decisions:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError("AI 建议决定格式无效")
        if row["id"] in mapping:
            raise ValueError("同一 AI 建议不能重复提交")
        mapping[row["id"]] = row
    if set(mapping) != {row["id"] for row in suggestions}:
        raise ValueError("请对每一项 AI 建议作出采纳、修改或拒绝决定")

    candidate = copy.deepcopy(project)
    processed = []
    stamp = now()
    for original in suggestions:
        decision = mapping[original["id"]]
        status = decision.get("status")
        reason = decision.get("reason", "")
        if status not in STATUSES:
            raise ValueError(original["id"] + " 尚未作出有效决定")
        if not isinstance(reason, str) or len(reason) > 300:
            raise ValueError(original["id"] + " 的处理说明不能超过 300 字")
        if status in ("rejected", "modified") and len(reason.strip()) < 2:
            raise ValueError(original["id"] + "：拒绝或修改须填写原因")
        value = original.get("after") if status == "accepted" else original.get("before") if status == "rejected" else decision.get("modified")
        if status == "modified" and value is None:
            raise ValueError(original["id"] + "：请填写修改后的 JSON 值")
        _set_value(candidate, original["path"], value)
        processed.append({**copy.deepcopy(original), "status": status, "reason": reason.strip(),
                          "finalValue": copy.deepcopy(value), "decidedBy": reviewer.strip(), "decidedAt": stamp})
    candidate["aiSuggestions"] = processed
    candidate["aiReview"] = {
        "pending": 0,
        "accepted": sum(row["status"] == "accepted" for row in processed),
        "rejected": sum(row["status"] == "rejected" for row in processed),
        "modified": sum(row["status"] == "modified" for row in processed),
        "reviewer": reviewer.strip(), "at": stamp,
        "note": note.strip()[:300] if isinstance(note, str) else "",
    }
    candidate["review"] = {"status": "pending", "note": "AI 建议已处理，仍须复核完整工程配置"}
    return mark_draft(candidate)


def publish(project, reviewer, note, acknowledged, elapsed=None):
    ensure(project)
    if pending_count(project):
        raise ValueError(f"仍有 {pending_count(project)} 项 AI 建议未处理")
    fp = fingerprint(project)
    project["review"] = {"status": "confirmed", "reviewer": reviewer.strip(), "note": note.strip(),
                         "at": now(), "configurationFingerprint": fp,
                         "reviewElapsedSeconds": elapsed,
                         "scope": "本地人工记录，非身份认证或官方验收"}
    project["publication"] = {"status": "published", "publishedAt": now(), "publishedBy": reviewer.strip(),
                              "revision": project.get("revision", 1), "configurationFingerprint": fp}
    return project


def publishable(project):
    publication = project.get("publication") or {}
    review = project.get("review") or {}
    return (review.get("status") == "confirmed" and publication.get("status") == "published"
            and publication.get("revision") == project.get("revision", 1)
            and publication.get("configurationFingerprint") == fingerprint(project)
            and pending_count(project) == 0)
