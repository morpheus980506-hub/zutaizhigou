"""Reproducible local structural benchmark; supplemental cases are NOT blind tests."""
import json
import platform
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import assurance, engine


def make_case(name, types, edges):
    devices = [{"id": f"D{i:03}", "name": f"{typ}-{i}", "type": typ} for i, typ in enumerate(types)]
    points = []
    for d in devices:
        for tag, unit, hi, init in (("P", "kW", 200, 60), ("TEMP", "°C", 120, 30)):
            points.append(dict(deviceId=d["id"], tag=tag, name=d["name"] + tag, kind="measure", unit=unit, min=0, max=hi, init=init, alarmHigh=hi * .9))
    return dict(name=name, industry="合成结构测试", requirement="监测设备测量值，生成运行总览、阈值告警和趋势；结构与点位绑定须可复核。", devices=devices, points=points,
                connections=[{"from": f"D{a:03}", "to": f"D{b:03}", "kind": k} for a, b, k in edges])


def main():
    evaluation = ROOT / "data/evaluation"
    evaluation.mkdir(exist_ok=True)
    extras = {
        "microgrid": make_case("光储充与后备供电（合成结构验证）", ["incoming", "busbar", "pv", "inverter", "storage", "ups", "meter", "load"], [(0, 1, "electrical"), (2, 3, "electrical"), (3, 1, "electrical"), (4, 1, "electrical"), (1, 5, "electrical"), (5, 6, "electrical"), (6, 7, "electrical")]),
        "wide_48": make_case("48 台设备宽层布局", ["incoming", "busbar"] + ["load"] * 46, [(0, 1, "electrical")] + [(1, i, "electrical") for i in range(2, 48)]),
        "process_ring": make_case("带回路工艺连接（应提示人工核对）", ["tank", "pump", "valve", "manifold"], [(0, 1, "process"), (1, 2, "process"), (2, 3, "process"), (3, 0, "process")]),
        "single_meter": make_case("单设备最小场景", ["meter"], []),
    }
    for key, value in extras.items():
        (evaluation / (key + ".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    cases = [(f.stem, json.loads(f.read_text(encoding="utf-8")), "原有自拟场景") for f in sorted((ROOT / "data/samples").glob("*.json"))]
    cases += [(key, value, "本轮合成结构案例，非盲测") for key, value in extras.items()]
    results = []
    for key, value, source in cases:
        durations, fingerprints = [], set()
        p = None
        for _ in range(5):
            t0 = time.perf_counter()
            p = engine.generate(value, mode="offline")
            durations.append((time.perf_counter() - t0) * 1000)
            fingerprints.add(assurance.fingerprint(assurance.configuration(p)))
        result = dict(id=key, name=value["name"], source=source, devices=len(p["devices"]), points=len(p["points"]), connections=len(p["connections"]), pages=len(p["pages"]),
                      medianMs=round(statistics.median(durations), 2), maxMs=round(max(durations), 2), runs=5, deterministic=len(fingerprints) == 1,
                      audit=p["audit"], inputFingerprint=p["inputFingerprint"])
        results.append(result)
        print(f"{key}: {result['devices']} devices, {result['medianMs']} ms median, errors={p['audit']['errors']}, warnings={p['audit']['warnings']}, deterministic={result['deterministic']}")
    report = dict(at=datetime.now().astimezone().isoformat(timespec="seconds"), python=platform.python_version(), platform=platform.platform(), mode="offline", repeats=5,
                  scope="本机生成与独立结构检查，非真实模型评测、非真实设备验证、非独立盲测；不包含浏览器渲染耗时。", cases=results)
    folder = ROOT / "docs/verification"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "benchmark.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 本地结构评测", "", report["scope"], "", f"环境：Python {report['python']}；{report['platform']}。每例重复生成 5 次。", "", "| 案例 | 设备/点位/连接 | 页面 | 中位耗时 ms | 最大耗时 ms | 错误/提示 | 配置复现一致 |", "|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['name']} | {r['devices']}/{r['points']}/{r['connections']} | {r['pages']} | {r['medianMs']} | {r['maxMs']} | {r['audit']['errors']}/{r['audit']['warnings']} | {'是' if r['deterministic'] else '否'} |")
    lines += ["", "提示保留了样例无测点汇管和回路连接等情况。回路案例的断环仅用于布局，不证明工程允许断开；须人工核对。", "", "补充案例由本轮开发编写，只证明已测结构的表现。不能据此宣称跨行业泛化已充分验证。", "", "复现：`python scripts/evaluate.py`。原始输入位于 `data/samples/` 与 `data/evaluation/`，完整问题与耗时记录见同目录 benchmark.json。"]
    (folder / "本地结构评测.md").write_text("\n".join(lines), encoding="utf-8")
    return 0 if all(r["audit"]["ok"] and r["deterministic"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
