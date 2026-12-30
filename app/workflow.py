"""Revisioned local engineering workflow. No external services or dependencies."""
from __future__ import annotations

import copy
import csv
import io
import json
import time
import uuid
import zipfile
from datetime import datetime

from . import assurance, engine, governance
from .version import VERSION as APP_VERSION


class Conflict(ValueError):
    pass


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def raw_input(p):
    return copy.deepcopy(p.get("rawInputs") or dict(name=p["title"], industry=p.get("industry", ""), requirement=p.get("requirement", ""), **p["inputs"]))


class Workflow:
    def __init__(self, root, load, save, lock):
        self.root, self.load, self.save, self.lock = root, load, save, lock
        self.drafts = {}

    def history_path(self, pid):
        return self.root / "data" / "history" / pid

    def snapshot(self, p):
        folder = self.history_path(p["id"])
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"r{p.get('revision', 1):06d}.json"
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(p, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        tmp.replace(dest)

    def history(self, pid):
        with self.lock:
            p = self.load(pid)
            rows = []
            for f in sorted(self.history_path(pid).glob("r*.json"), reverse=True):
                v = json.loads(f.read_text(encoding="utf-8"))
                rows.append({"revision": v.get("revision", 1), "updatedAt": v.get("updatedAt", v.get("createdAt")), "note": v.get("changeNote", "初始生成"), "review": v.get("review", {}), "fingerprint": assurance.fingerprint(assurance.configuration(v))})
            if not rows:
                rows = [{"revision": p.get("revision", 1), "updatedAt": p.get("updatedAt"), "note": "原始工程", "review": p.get("review", {"status": "pending"})}]
            return rows

    def preview(self, pid, body):
        with self.lock:
            current = self.load(pid)
            if body.get("baseRevision") != current.get("revision", 1):
                raise Conflict("工程已更新，请重新打开后再修改")
            if "restoreRevision" in body:
                rev = body["restoreRevision"]
                if type(rev) is not int or rev < 1:
                    raise ValueError("历史版本号无效")
                path = self.history_path(pid) / f"r{rev:06d}.json"
                if not path.is_file():
                    raise ValueError("历史版本不存在")
                candidate = json.loads(path.read_text(encoding="utf-8"))
            else:
                candidate = None
        if candidate is None:
            inp = body.get("input", raw_input(current))
            mode = body.get("mode", "offline")
            candidate = engine.generate(inp, mode=mode)
            if candidate.get("engine", {}).get("mode") == "ai":
                baseline = engine.generate(inp, mode="offline")
                governance.prepare_ai(candidate, baseline)
            else:
                governance.ensure(candidate)
            impact = assurance.impact_analysis(raw_input(current), raw_input(candidate), current, candidate, mode)
            if mode == "offline":
                candidate = assurance.merge_incremental(current, candidate, impact)
            else:
                candidate["lastImpact"] = impact
            overrides = body.get("overrides", current.get("overrides", {}))
            assurance.apply_overrides(candidate, overrides)
            candidate["overrides"] = copy.deepcopy(overrides)
        candidate["id"] = pid
        candidate["createdAt"] = current["createdAt"]
        candidate["revision"] = current.get("revision", 1) + 1
        candidate["review"] = {"status": "pending", "note": "配置修改后须重新人工复核"}
        governance.mark_draft(candidate)
        note = body.get("note", "")
        if not isinstance(note, str) or not 2 <= len(note.strip()) <= 300:
            raise ValueError("请填写 2—300 字的修改说明")
        candidate["changeNote"] = note.strip()
        candidate["validation"] = engine.validate_project(candidate)
        candidate["audit"] = assurance.audit(candidate)
        candidate["configurationFingerprint"] = assurance.fingerprint(assurance.configuration(candidate))
        candidate["inputFingerprint"] = assurance.fingerprint(raw_input(candidate))
        diff = assurance.changes(current, candidate)
        candidate["lastChangeCount"] = diff["count"]
        token = uuid.uuid4().hex
        with self.lock:
            self.drafts = {k: v for k, v in self.drafts.items() if time.monotonic() - v["time"] < 900}
            if len(self.drafts) >= 32:
                oldest = min(self.drafts, key=lambda k: self.drafts[k]["time"])
                self.drafts.pop(oldest)
            self.drafts[token] = {"pid": pid, "base": current.get("revision", 1), "project": copy.deepcopy(candidate), "time": time.monotonic()}
        return {"draftId": token, "project": candidate, "diff": diff, "expiresInSeconds": 900}

    def commit(self, pid, body):
        with self.lock:
            current = self.load(pid)
            draft = self.drafts.get(str(body.get("draftId", "")))
            if not draft or draft["pid"] != pid or time.monotonic() - draft["time"] >= 900:
                raise Conflict("修改预览已过期，请重新预览")
            if draft["base"] != current.get("revision", 1) or body.get("baseRevision") != draft["base"]:
                raise Conflict("工程版本冲突：其他窗口已保存，请重新预览")
            p = draft["project"]
            p["audit"] = assurance.audit(p)
            if not p["audit"]["ok"]:
                raise ValueError("独立检查存在错误，不能保存该草稿")
            self.snapshot(current)
            self.save(p)
            self.snapshot(p)
            self.drafts.pop(body["draftId"])
            return p

    def resolve_ai(self, pid, body):
        with self.lock:
            current = self.load(pid)
            if body.get("baseRevision") != current.get("revision", 1):
                raise Conflict("工程已更新，请重新打开后再处理 AI 建议")
            candidate = governance.apply_decisions(current, body.get("decisions"), body.get("reviewer", ""), body.get("note", ""))
            candidate["id"] = pid
            candidate["createdAt"] = current["createdAt"]
            candidate["revision"] = current.get("revision", 1) + 1
            candidate["changeNote"] = "AI 建议逐项人工确认"
            candidate["validation"] = engine.validate_project(candidate)
            candidate["audit"] = assurance.audit(candidate)
            if not candidate["audit"]["ok"]:
                raise ValueError("AI 决定导致独立检查失败，请保持点位与告警等相关配置一致")
            candidate["configurationFingerprint"] = assurance.fingerprint(assurance.configuration(candidate))
            candidate["inputFingerprint"] = assurance.fingerprint(raw_input(candidate))
            diff = assurance.changes(current, candidate)
            candidate["lastChangeCount"] = diff["count"]
            self.snapshot(current)
            self.save(candidate)
            self.snapshot(candidate)
            return candidate

    def confirm(self, pid, body):
        with self.lock:
            p = self.load(pid)
            if body.get("baseRevision") != p.get("revision", 1):
                raise Conflict("版本已变化，请重新复核")
            reviewer, note = body.get("reviewer", ""), body.get("note", "")
            if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 40 or not isinstance(note, str) or not 5 <= len(note.strip()) <= 500:
                raise ValueError("请填写复核人（1—40 字）和复核记录（5—500 字）")
            if body.get("acknowledged") is not True:
                raise ValueError("须确认已核对需求、阈值、绑定和检查提示")
            p["audit"] = assurance.audit(p)
            if not p["audit"]["ok"]:
                raise ValueError("独立检查存在错误，不能确认")
            if p.get("review", {}).get("status") == "confirmed":
                raise Conflict("此版本已复核；修改配置后可复核新版本")
            elapsed = body.get("reviewElapsedSeconds")
            if elapsed is not None and (type(elapsed) not in (int, float) or not 0 <= elapsed <= 604800):
                raise ValueError("复核耗时记录无效")
            self.snapshot(p)
            governance.publish(p, reviewer, note, body.get("acknowledged"), elapsed)
            p["review"]["changeCount"] = p.get("lastChangeCount", 0)
            self.save(p)
            self.snapshot(p)
            return p

    def evidence(self, pid):
        with self.lock:
            p = self.load(pid)
            history = self.history(pid)
        audit = assurance.audit(p)
        files = {
            "project.json": p,
            "input.json": raw_input(p),
            "audit.json": audit,
            "review.json": p.get("review", {"status": "pending"}),
            "ai-suggestions.json": p.get("aiSuggestions", []),
            "ai-review.json": p.get("aiReview", {}),
            "publication.json": p.get("publication", {"status": "draft"}),
            "change-impact.json": p.get("lastImpact", {}),
            "history.json": history,
            "generation-trace.json": {"trace": p.get("trace", []), "totalMs": p.get("traceTotalMs"), "engine": p.get("engine"), "aiDecisions": p.get("aiDecisions", {})},
            "requirement-review.json": {"requirement": p.get("requirement", ""), "candidateMappings": p.get("requirementItems", []), "literalThresholdChecks": audit.get("requirementThresholds", []), "note": "映射为候选承载关系；阈值仅按显式点名与单位做保守匹配，未自动证明逐条需求满足。请结合复核记录核查。"},
        }
        raw = {name: json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") for name, value in files.items()}
        inp = raw_input(p)
        for table in assurance.TABLES:
            fields = list({"devices": ("id", "name", "type"), "connections": ("from", "to", "kind", "label"), "points": ("deviceId", "tag", "name", "kind", "unit", "min", "max", "init", "alarmLow", "alarmHigh", "writable")}[table])
            stream = io.StringIO(newline="")
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for row in inp[table]:
                # Formula-like strings remain data when opened in spreadsheet software.
                writer.writerow({k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else str(v).lower() if isinstance(v, bool) else v) for k, v in row.items()})
            raw[table + ".csv"] = stream.getvalue().encode("utf-8-sig")
        raw["README.txt"] = (f"组态智构 工程证据包\n应用版本：{APP_VERSION}\n工程：{p['title']}\n版本：r{p.get('revision', 1)}\n导出时间：{now()}\n复核状态：{p.get('review', {}).get('status', 'pending')}\n数据源：内置仿真，非现场实测。\n独立检查只覆盖结构规则，不代表官方评分或语义需求全部满足。\n输入 JSON 可导入再生成；自定义页名和绑定保存在 project.json 的 overrides 中。\n复核记录为本地填写，未认证身份。SHA-256 清单用于内容一致性核对，不提供签名或防篡改证明。\nCSV 为便于表格查看而转义公式前缀，精确复现以 input.json 为准。\n").encode("utf-8")
        manifest = {"version": assurance.VERSION, "appVersion": APP_VERSION, "projectId": pid, "revision": p.get("revision", 1), "configurationFingerprint": assurance.fingerprint(assurance.configuration(p)), "files": {k: __import__("hashlib").sha256(v).hexdigest() for k, v in raw.items()}}
        raw["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in raw.items():
                archive.writestr(name, data)
        return buf.getvalue()
