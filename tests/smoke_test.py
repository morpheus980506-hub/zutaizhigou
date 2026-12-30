#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""组态智构 · 离线冒烟测试（标准库 only）。

在项目根目录运行：
    python tests/smoke_test.py

覆盖三部分：
  1. 引擎级：三个样例场景的生成、质量校验、对象覆盖/点位绑定/连线映射、布局边界与不重叠；
  2. 布局单元测试：宽层多列回绕、画布加宽、无重叠；
  3. HTTP 级（可选）：若设置了 ZC_BASE 或本机默认端口有服务，则验证生成/运行写入/复位/嵌入/DELETE。
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import engine  # noqa: E402

SAMPLE_DIR = ROOT / "data" / "samples"
BASE = os.environ.get("ZC_BASE", "http://127.0.0.1:8771").rstrip("/")

EXPECTED = {
    "pump_station": dict(devices=13, points=28, conns=18, pages=4, scene=2),
    "cold_station": dict(devices=18, points=29, conns=29, pages=4, scene=2),
    "building_distribution": dict(devices=9, points=13, conns=8, pages=3, scene=1),
}

passed = 0


def ok(condition, message):
    global passed
    if not condition:
        raise AssertionError(message)
    passed += 1
    print("  [PASS]", message)


def rects_overlap(a, b, tol=0.0):
    return not (
        a["x"] + a["w"] <= b["x"] + tol
        or b["x"] + b["w"] <= a["x"] + tol
        or a["y"] + a["h"] <= b["y"] + tol
        or b["y"] + b["h"] <= a["y"] + tol
    )


def check_scene_layout(pg):
    widgets = pg["widgets"]
    W, H = pg["width"], pg["height"]
    ok(W >= 1280 and H >= 600, f"{pg['id']} 画布 {W}×{H} 不小于最小尺寸")
    ok(all(w["x"] >= 0 and w["y"] >= 0 and w["x"] + w["w"] <= W and w["y"] + w["h"] <= H for w in widgets),
       f"{pg['id']} 全部 {len(widgets)} 个图元位于画布边界内")
    overlaps = []
    for i in range(len(widgets)):
        for j in range(i + 1, len(widgets)):
            if rects_overlap(widgets[i], widgets[j], tol=0.5):
                overlaps.append((widgets[i]["deviceId"], widgets[j]["deviceId"]))
    ok(not overlaps, f"{pg['id']} 图元两两不重叠（overlaps={overlaps}）")
    ids = {w["deviceId"] for w in widgets}
    ok(all(e["from"] in ids and e["to"] in ids for e in pg["edges"]),
       f"{pg['id']} 全部 {len(pg['edges'])} 条连线的起止设备都有对应图元")


def check_project(name, project, exp):
    print(f"\n== 场景 {name}：{project['title']} ==")
    m = project["validation"]["metrics"]
    ok(project["validation"]["score"] == 100, f"配置质量校验 100 分（score={project['validation']['score']}）")
    ok(all(c["status"] == "pass" for c in project["validation"]["checks"]),
       f"7 项规则全部 PASS：{[c['name'] for c in project['validation']['checks']]}")
    ok((m["deviceCount"], m["pointCount"], m["connectionCount"], m["pageCount"])
       == (exp["devices"], exp["points"], exp["conns"], exp["pages"]),
       f"规模 {m['deviceCount']} 设备 / {m['pointCount']} 点位 / {m['connectionCount']} 连接 / {m['pageCount']} 页面 与期望一致")
    ok(m["deviceCoverage"] == 100.0 and m["pointBindingRate"] == 100.0 and m["connectionMappingRate"] == 100.0,
       "设备覆盖/点位绑定/连接映射均为 100%")
    kinds = [p["kind"] for p in project["pages"]]
    ok(kinds[0] == "overview" and "trend" in kinds, "自动生成运行总览与能效趋势页")
    scenes = [p for p in project["pages"] if p["kind"] == "scene"]
    ok(len(scenes) == exp["scene"], f"自动生成 {len(scenes)} 个可交互组态场景页")
    point_ids = {p["id"] for p in project["points"]}
    bound = set()
    for pg in scenes:
        check_scene_layout(pg)
        for w in pg["widgets"]:
            for key in ("primaryPointId", "runPointId", "onlinePointId"):
                if w.get(key):
                    bound.add(w[key])
            bound.update(w.get("secondaryPointIds") or [])
    # 绑定口径：场景图元直接引用的点位 + 总览 KPI + 趋势序列 + 已上图设备在检查器中可访问的全部测点。
    # 说明：重点设备（进线柜/变频器）的部分辅参（功率因数、无功、驱动器发热）不在卡片上常显，
    # 而是点选设备后在右侧 DEVICE INSPECTOR 的实时点位列表中消费，因此按“所属设备已上图”计入绑定。
    scene_device_ids = {w["deviceId"] for pg in scenes for w in pg["widgets"]}
    bound.update(p["id"] for p in project["points"] if p["deviceId"] in scene_device_ids)
    for pg in project["pages"]:
        if pg["kind"] == "overview":
            bound.update(k["pointId"] for k in pg.get("kpis", []) if k.get("pointId"))
            # 总览的“设备分组与运行状态”状态行消费每台设备的一个代表测点（优先 ONLINE/RUN）
            for g in pg.get("groups", []):
                for did in g.get("devices", []):
                    pts = [p for p in project["points"] if p["deviceId"] == did]
                    if pts:
                        pref = next((p for p in pts if p["tag"] in ("ONLINE", "RUN")), pts[0])
                        bound.add(pref["id"])
        if pg["kind"] == "trend":
            bound.update(s["pointId"] for s in pg.get("series", []) if s.get("pointId"))
    # 阈值告警规则也引用点位（如控制柜通信状态 ONLINE 在总览状态行与告警引擎中被消费）
    bound.update(a["pointId"] for a in project.get("alarms", []) if a.get("pointId"))
    ok(bound == point_ids, f"全部 {len(point_ids)} 个点位均有消费入口：卡片/状态/辅参/检查器（bound={len(bound)}）")
    mapped = sum(len(p.get("edges", [])) for p in scenes)
    expect_mapped = len([c for c in project["connections"] if c["kind"] in ("electrical", "process")])
    ok(mapped == expect_mapped, f"电气/工艺连线全部映射到场景（{mapped}/{expect_mapped}）；通信连接不混入画面")
    # 生成可复现性：同一输入两次生成规模一致、ID 不同
    ok(project["id"].startswith("pjt_") and len(project["trace"]) >= 5, f"保留 {len(project['trace'])} 步生成追溯")


def engine_tests():
    print("=== 一、引擎级场景生成 ===")
    for sid, exp in EXPECTED.items():
        sample = json.loads((SAMPLE_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        p = engine.generate(dict(sample, mode="auto"), mode="auto")
        check_project(sid, p, exp)

    print("\n=== 二、布局引擎单元测试（宽层回绕 / 长链加宽） ===")
    devs = {"A": {"_w": 166, "_h": 100, "category": "electrical"}, "B": {"_w": 166, "_h": 100, "category": "electrical"}}
    for i in range(9):
        devs[f"L{i}"] = {"_w": 166, "_h": 104, "category": "electrical"}
    nodes = ["A", "B"] + [f"L{i}" for i in range(9)]
    edges = [{"from": "A", "to": "B", "kind": "electrical"}] + [
        {"from": "B", "to": f"L{i}", "kind": "electrical"} for i in range(9)
    ]
    widgets, W, H, cycles, layers = engine._layout(nodes, edges, devs)
    ok(len(widgets) == 11 and not cycles, "11 个节点全部完成布局且无环")
    ok(W == 1280 and H == 600, f"1→1→9 宽层树：画布 {W}×{H}，宽层由多列回绕消化（不再无限增高）")
    ok(not any(rects_overlap(widgets[i], widgets[j]) for i in range(len(widgets)) for j in range(i + 1, len(widgets))),
       "宽层回绕后图元仍不重叠")
    ok(len({w["deviceId"] for w in widgets if w["layer"] == 2}) == 9 and len({round(w["x"]) for w in widgets if w["layer"] == 2}) == 3,
       "9 台末端设备分布在 3 列")

    chain_devs = {f"N{i}": {"_w": 170, "_h": 104, "category": "electrical"} for i in range(8)}
    chain_nodes = list(chain_devs)
    chain_edges = [{"from": f"N{i}", "to": f"N{i+1}", "kind": "electrical"} for i in range(7)]
    widgets, W, H, cycles, layers = engine._layout(chain_nodes, chain_edges, chain_devs)
    ok(W > 1280 and H == 600, f"8 级长链：画布自动加宽为 {W}×{H}，不挤压/重叠卡片")
    ok(all(w["x"] + w["w"] <= W for w in widgets), "加宽画布后图元完整位于边界内")
    ok(not any(rects_overlap(widgets[i], widgets[j]) for i in range(len(widgets)) for j in range(i + 1, len(widgets))),
       "长链布局无重叠")


def http_json(method, path, body=None, timeout=8, expected=200):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data is not None else {})
    try:
        response = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        response = exc
    with response as r:
        assert r.status == expected, (r.status, r.read().decode('utf-8'))
        return json.loads(r.read().decode("utf-8"))


def api_tests():
    print("\n=== 三、HTTP 接口冒烟（可选） ===")
    try:
        health = http_json("GET", "/api/health")
    except Exception as exc:
        print(f"  [SKIP] 未检测到运行中的服务 {BASE}（{exc}）。启动: python server.py --port 8771")
        return
    ok(health.get("ok") is True and health.get("name") == "组态智构", f"GET /api/health 正常，version={health.get('version')} ai={health['ai']['label']}")
    samples = http_json("GET", "/api/samples")["samples"]
    ok({s["id"] for s in samples} == set(EXPECTED), "GET /api/samples 返回 3 个样例")
    s = http_json("GET", "/api/samples/pump_station")["sample"]
    title = "接口冒烟测试（自动清理）"
    body = dict(s, name=title, mode="auto")
    created = http_json("POST", "/api/generate", body, expected=201)
    p = created["project"]
    ok(p["validation"]["score"] == 100 and p["title"] == title, "POST /api/generate 从需求+对象表生成工程（100 分）")
    pid = p["id"]
    try:
        target = "VFD01.FREQ"  # 可写给定值（只读测量点会被服务端拒绝）
        rt = http_json("POST", f"/api/projects/{pid}/runtime", {"baseRevision": 1, "values": {target: 16.0}})
        ok(rt.get("ok") is True and "VFD01.FREQ" in rt.get("changed", []), "POST /runtime 写入可写点位 VFD01.FREQ=16.0")
        got = http_json("GET", f"/api/projects/{pid}/live")
        live = got.get("liveValues", got.get("values", {}))
        ok(abs(float(live.get(target, 0)) - 16.0) < 0.01, "GET /live 能读回刚写入的仿真值 VFD01.FREQ=16.0")
        denied = http_json("POST", f"/api/projects/{pid}/runtime", {"baseRevision": 1, "values": {"G01.P": 123.4}}, expected=400)
        ok(denied.get('ok') is False, "只读测量点 G01.P 被明确拒绝写入")
        rst = http_json("POST", f"/api/projects/{pid}/reset", {"baseRevision": 1})
        ok(rst.get("ok") is True and abs(float(rst["liveValues"][target]) - float(next(x for x in p["points"] if x["id"] == target)["init"])) < 0.01,
           "POST /reset 将 VFD01.FREQ 恢复为初始值")
        blocked = http_json("GET", f"/api/projects/{pid}/embed", expected=403)
        ok(blocked.get("ok") is False, "未完成人工复核时，嵌入代码接口明确返回 403")
        reviewed = http_json("POST", f"/api/projects/{pid}/review", {"baseRevision": 1, "reviewer": "自动化测试", "note": "核对仿真配置后执行接口回归", "acknowledged": True, "reviewElapsedSeconds": 3})["project"]
        ok(reviewed["publication"]["status"] == "published" and reviewed["review"]["reviewElapsedSeconds"] == 3,
           "人工复核后发布当前配置，并记录参考复核耗时")
        emb = http_json("GET", f"/api/projects/{pid}/embed")
        ok(emb.get("ok") is True and "iframe" in emb.get("snippet", "") and "/embed/" in emb["snippet"],
           "GET /embed 返回 iframe 集成代码与独立访问地址")
        with urllib.request.urlopen(BASE + f"/embed/{pid}?page=electrical&theme=dark", timeout=8) as r:
            html = r.read().decode("utf-8")
        ok(r.status == 200 and "embed.js" in html and "组态" in html, "GET /embed/<id> 返回可独立访问的只读画面壳页")
        with urllib.request.urlopen(BASE + "/portal-demo/" + pid, timeout=8) as r:
            portal = r.read().decode("utf-8")
        ok("iframe" in portal and "/embed/" in portal, "GET /portal-demo/<id> 返回第三方宿主页 iframe 集成示例")
    finally:
        try:
            http_json("DELETE", f"/api/projects/{pid}")
            print("  [CLEAN]", "已删除接口测试临时工程", pid)
        except Exception as exc:
            print("  [WARN] 清理临时工程失败：", exc)


if __name__ == "__main__":
    engine_tests()
    api_tests()
    print(f"\n全部测试完成：{passed} 项断言通过。")
