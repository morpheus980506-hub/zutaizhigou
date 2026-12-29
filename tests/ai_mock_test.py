# -*- coding: utf-8 -*-
"""AI 增强路径的离线契约测试。

用本地 Mock 的 OpenAI 兼容 /v1/chat/completions 端点验证：
  1) 合法语义建议能被采纳（引擎模式 ai，摘要/页面名/KPI 更新，分数仍 100）；
  2) 指向不存在点位的幻觉建议会被白名单拒绝，工程不被破坏；
  3) 接口不可达时自动降级到离线知识引擎，仍然生成 100 分工程。

不访问外网、不需要任何真实 API Key；只依赖 Python 标准库。
"""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import engine  # noqa: E402

passed = 0


def ok(cond, message):
    global passed
    if not cond:
        raise AssertionError(message)
    passed += 1
    print("  [PASS]", message)


class MockLLM(BaseHTTPRequestHandler):
    reply = {}
    calls = []

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n).decode("utf-8"))
        MockLLM.calls.append({"path": self.path, "body": body})
        content = json.dumps(MockLLM.reply, ensure_ascii=False)
        payload = {"id": "mock", "choices": [{"message": {"role": "assistant", "content": content}}]}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        return


def sample():
    return json.loads((ROOT / "data" / "samples" / "pump_station.json").read_text(encoding="utf-8"))


def main():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), MockLLM)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    saved = {k: os.environ.get(k) for k in ("AI_BASE_URL", "AI_MODEL", "AI_API_KEY")}
    try:
        os.environ.update({"AI_BASE_URL": f"http://127.0.0.1:{port}/v1", "AI_MODEL": "mock-lab", "AI_API_KEY": ""})

        print("== 1. 合法 AI 语义建议被采纳 ==")
        MockLLM.reply = {
            "summary": "面向园区能源泵站的一体化监控方案：以进线功率、瞬时流量、出口压力、清水池液位与变压器负载为核心指标，结合一次图、工艺流程与趋势视图，实现供配电与供水系统的协同监视与阈值告警。",
            "kpis": ["G01.P", "FT01.FLOW", "PT01.PRESS", "TANK01.LEVEL", "T01.LOAD"],
            "trendPoints": ["G01.P", "FT01.FLOW", "PT01.PRESS"],
            "pages": [
                {"kind": "overview", "name": "能源泵站总览", "description": "核心能效指标与全站设备态势总览。"},
                {"kind": "electrical", "name": "供配电系统图", "description": "进线、变压、母线、馈线与机泵的供配电拓扑。"},
                {"kind": "process", "name": "供水工艺监控", "description": "清水池、水泵、出口压力与流量的工艺链路。"},
                {"kind": "trend", "name": "能效趋势分析", "description": "关键参数的实时趋势与负载变化观察。"},
            ],
            "alarms": [{"pointId": "G01.P", "high": 230, "low": None, "level": "critical", "message": "总进线有功功率超限"}],
            "insights": ["优先关注进线功率与变压器负载率的联动变化", "出口压力与流量共同反映供水工况", "两个变频器可分别调节两台泵"],
            "reuseNote": "可复用于具有进线-变压-变频-机泵/风机链路的工业动力站。",
        }
        p = engine.generate(dict(sample(), mode="auto"), mode="auto")
        ok(p["engine"]["mode"] == "ai" and p["engine"]["label"] == "AI增强 · mock-lab", "engine.mode=ai，标签为 AI增强 · mock-lab")
        ok(p["summary"].startswith("面向园区能源泵站"), "模型给出的方案解读写入工程 summary")
        pg = {x["kind"]: x for x in p["pages"] if x["kind"] in ("overview", "trend")}
        cg = {x.get("scene"): x for x in p["pages"] if x["kind"] == "scene"}
        ok(pg["overview"]["name"] == "能源泵站总览", "模型重命名 overview 页面")
        ok(cg["electrical"]["name"] == "供配电系统图" and cg["process"]["name"] == "供水工艺监控", "模型重命名两幅组态场景页")
        ok([k["pointId"] for k in pg["overview"]["kpis"]] == MockLLM.reply["kpis"], "KPI 选点采纳模型建议（均在基准白名单内）")
        ok([s["pointId"] for s in pg["trend"]["series"]] == MockLLM.reply["trendPoints"], "趋势通道采纳模型建议")
        gp = next(x for x in p["points"] if x["id"] == "G01.P")
        ok(abs(float(gp["alarmHigh"]) - 230.0) < 1e-9, "量程内的告警阈值建议（G01.P high=230）被写入")
        ok(p["insights"][0] == "优先关注进线功率与变压器负载率的联动变化", "模型洞察写入工程 insights")
        ok(p["validation"]["score"] == 100 and all(c["status"] == "pass" for c in p["validation"]["checks"]), "采纳 AI 建议后质量校验仍为 100 分（7/7 PASS）")
        ok(any("AI语义增强" in s.get("title", "") for s in p["trace"]), "生成追溯出现“AI语义增强”步骤")
        call = MockLLM.calls[-1]
        ok(call["path"] == "/v1/chat/completions" and call["body"]["model"] == "mock-lab", "请求走 OpenAI 兼容 /v1/chat/completions，携带配置的模型名")
        user = json.loads(call["body"]["messages"][1]["content"])
        ok(user["baseline"]["kpis"] and user["points"] and user["devices"], "请求上下文包含设备/点位/基线，模型只做语义层面决策")

        print("== 2. 幻觉点位与越界阈值被拒绝 ==")
        base = engine.generate(dict(sample(), mode="offline"), mode="offline")
        base_gp = next(x for x in base["points"] if x["id"] == "G01.P")
        MockLLM.reply = {
            "summary": "这是一个通过严格白名单校验的测试摘要，用于验证不存在的点位不会被引擎采纳，以保证工程配置安全可信。",
            "kpis": ["GHOST.1", "GHOST.2", "GHOST.3"],
            "trendPoints": ["GHOST.X", "GHOST.Y"],
            "pages": [{"kind": "overview", "name": "安全总览", "description": "合法页名与描述可以更新。"}],
            "alarms": [
                {"pointId": "GHOST.1", "high": 100, "level": "critical"},
                {"pointId": "G01.P", "high": 999999, "level": "critical"},
            ],
            "insights": ["只接受合法点位"],
        }
        q = engine.generate(dict(sample(), mode="auto"), mode="auto")
        qpg = {x["kind"]: x for x in q["pages"] if x["kind"] in ("overview", "trend")}
        ok([k["pointId"] for k in qpg["overview"]["kpis"]] == [k["pointId"] for k in next(x for x in base["pages"] if x["kind"] == "overview")["kpis"]],
           "不存在的 KPI 点位全部被拒，保留基线选点")
        ok([s["pointId"] for s in qpg["trend"]["series"]] == [s["pointId"] for s in next(x for x in base["pages"] if x["kind"] == "trend")["series"]],
           "不存在的趋势点位全部被拒，保留基线趋势")
        qgp = next(x for x in q["points"] if x["id"] == "G01.P")
        ok(qgp["alarmHigh"] == base_gp["alarmHigh"], "越界阈值 999999 被拒，G01.P 上限保持不变")
        ok(qgp["alarmLow"] == base_gp["alarmLow"], "未提及的告警下限不受影响")
        ok(qpg["overview"]["name"] == "安全总览", "合法的页面命名仍被采纳")
        ok(q["validation"]["score"] == 100, "即使模型返回幻觉，工程仍 100 分可用")
        ok(q["engine"]["mode"] == "ai", "本次仍走 AI 增强路径（非法建议被清洗后）")

        print("== 3. 接口不可达时自动降级 ==")
        os.environ["AI_BASE_URL"] = "http://127.0.0.1:1/v1"  # 必然拒绝连接
        r = engine.generate(dict(sample(), mode="auto"), mode="auto")
        ok(r["engine"]["mode"] == "fallback", "连接失败时 engine.mode=fallback")
        ok(r["engine"].get("fallbackReason"), "记录 fallbackReason 便于审计")
        ok(r["validation"]["score"] == 100 and len(r["points"]) == 28 and len(r["pages"]) == 4, "降级后仍生成完整工程（100 分/28 点/4 页）")
        ok(r["summary"] and r["pages"][0]["name"], "降级后仍有离线生成的摘要与页面命名")
        ai_trace = next((s for s in r["trace"] if "降级" in s.get("detail", "")), None)
        ok(ai_trace is not None, "追溯中说明调用失败并自动降级")

        print("\nAI 增强契约测试全部通过：%d 项断言。" % passed)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        httpd.shutdown()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
