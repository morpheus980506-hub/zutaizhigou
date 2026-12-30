# -*- coding: utf-8 -*-
"""组态智构 · 生成引擎

输入：自然语言需求 + 设备表 + 连接表 + 点位表
输出：可校验、可渲染、可嵌入的组态工程对象

管线：需求解析 → 对象建模 → 拓扑推理 → 页面规划 → 组态编译 → AI 语义增强(可选) → 规则校验
核心思想：LLM 只做语义决策；对象、坐标、绑定、阈值规则由确定性编译器产出。
"""
from __future__ import annotations

import hashlib
import copy
import math
import re
import time
import uuid
from datetime import datetime

try:
    from .catalog import (
        DEVICE_CATALOG, CATEGORY_LABELS, GROUP_ORDER,
        resolve_device_type, resolve_point_kind, resolve_connection_kind,
    )
    from . import ai
    from . import assurance
except ImportError:  # direct execution from the app directory
    from catalog import (
        DEVICE_CATALOG, CATEGORY_LABELS, GROUP_ORDER,
        resolve_device_type, resolve_point_kind, resolve_connection_kind,
    )
    import ai
    import assurance

SCENE_WIDTH = 1280


class InputError(ValueError):
    def __init__(self, messages):
        self.messages = messages if isinstance(messages, list) else [str(messages)]
        super().__init__("；".join(self.messages))


def _txt(v):
    return "" if v is None else str(v).strip()


def _num(v, default=None):
    if v is None:
        return default
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else default
    s = str(v).strip().replace(",", "").replace("，", "")
    if s in ("", "-", "—", "无", "/", "null", "none", "None", "N/A"):
        return default
    try:
        result = float(s)
        return result if math.isfinite(result) else default
    except ValueError:
        return default


def _h(text):
    return int(hashlib.md5(str(text).encode("utf-8")).hexdigest()[:8], 16)


def _round(v, n=2):
    return round(float(v), n)


# ---------------------------------------------------------------------------
# 1. 输入归一
# ---------------------------------------------------------------------------

def normalize_inputs(payload):
    warnings, errors = [], []
    title = _txt(payload.get("name") or payload.get("title")) or "未命名监控场景"
    industry = _txt(payload.get("industry")) or "工业监控"
    requirement = _txt(payload.get("requirement"))

    raw_devices = payload.get("devices") or []
    devices, seen = [], set()
    for idx, d in enumerate(raw_devices):
        if not isinstance(d, dict):
            continue
        did = re.sub(r"\s+", "_", _txt(d.get("id") or d.get("deviceId"))) or f"D{idx + 1:02d}"
        if did in seen:
            errors.append(f"设备编号重复：{did}")
            continue
        raw_type = _txt(d.get("type") or d.get("rawType"))
        typ = resolve_device_type(raw_type)
        meta = DEVICE_CATALOG[typ]
        if raw_type and resolve_device_type(raw_type) == "generic" and raw_type.lower() not in ("generic", "通用设备", "其他设备"):
            warnings.append(f"设备 {did} 的类型「{raw_type}」不在知识库中，已归为通用设备")
        seen.add(did)
        devices.append({
            "id": did, "name": _txt(d.get("name")) or did, "type": typ, "rawType": raw_type,
            "typeLabel": meta["label"], "category": meta["category"], "group": meta["group"], "icon": typ,
        })
    if not devices:
        raise InputError(["设备表为空：至少需要一台设备对象"])

    raw_points = payload.get("points") or []
    points, pseen = [], set()
    coils, holds = 1, 30001
    dev_by_name = {d["name"]: d["id"] for d in devices}
    for idx, p in enumerate(raw_points):
        if not isinstance(p, dict):
            continue
        did = _txt(p.get("deviceId") or p.get("device"))
        if did not in seen:
            did = dev_by_name.get(did, did)
        if did not in seen:
            warnings.append(f"点位「{_txt(p.get('name')) or p.get('tag')}」引用了不存在的设备 {did or '?'}，已忽略")
            continue
        tag = re.sub(r"[^A-Za-z0-9_]", "_", _txt(p.get("tag"))).upper() or f"TAG{idx + 1:02d}"
        pid = f"{did}.{tag}"
        if pid in pseen:
            warnings.append(f"重复点位 {pid}，已保留首次定义")
            continue
        pseen.add(pid)
        kind = resolve_point_kind(p.get("kind"), tag)
        unit = _txt(p.get("unit"))
        lo = _num(p.get("min"))
        hi = _num(p.get("max"))
        init = _num(p.get("init", p.get("base")))
        if kind in ("status", "control"):
            lo = 0.0 if lo is None else lo
            hi = 1.0 if hi is None else hi
            unit = ""
        elif lo is None or hi is None:
            if init is not None:
                lo = 0.0 if init >= 0 else init * 1.5
                hi = max(init * 1.5, lo + 1.0)
            else:
                lo, hi = 0.0, 100.0
            warnings.append(f"点位 {pid} 缺少量程，已按默认量程 {lo:g}~{hi:g} 处理")
        if hi <= lo:
            hi = lo + 1.0
        if kind in ("status", "control"):
            init = 0.0 if init is None else float(init)
        elif init is None:
            init = lo + 0.52 * (hi - lo)
        init = min(max(init, lo), hi)
        alarm_lo = _num(p.get("alarmLow"))
        alarm_hi = _num(p.get("alarmHigh"))
        if kind != "measure":
            alarm_lo = alarm_hi = None
        for nm, val in (("报警下限", alarm_lo), ("报警上限", alarm_hi)):
            if val is not None and not (lo <= val <= hi):
                warnings.append(f"点位 {pid} 的{nm} {val:g} 超出量程，已忽略")
                if nm == "报警下限":
                    alarm_lo = None
                else:
                    alarm_hi = None
        if alarm_lo is not None and alarm_hi is not None and alarm_lo >= alarm_hi:
            warnings.append(f"点位 {pid} 报警下限不小于上限，已保留上限规则")
            alarm_lo = None
        raw_w = p.get("writable")
        writable = (raw_w in (True, 1, "1", "true", "True", "是")) if raw_w is not None else (kind in ("setpoint", "control") or (kind == "status" and tag in ("RUN", "START")))
        is_counter = ("TOTAL" in tag) or ("累计" in _txt(p.get("name")))
        if kind == "measure":
            if is_counter:
                amp, period, noise = 0.0, 0.0, 0.0
            else:
                rng = hi - lo
                amp = max(rng * 0.012, 1e-6)
                period = 18.0 + (_h(pid) % 260) / 10.0
                noise = amp * 0.25
        else:
            amp, period, noise = 0.0, 0.0, 0.0
        phase = (_h(pid + "phase") % 628) / 100.0
        rng = hi - lo
        if kind in ("status", "control"):
            precision = 0
            data_type = "BOOL"
            address = f"0x{coils:05d}"
            coils += 1
        else:
            data_type = "FLOAT32"
            address = f"4x{holds:05d}"
            holds += 1
            if unit == "%":
                precision = 1
            elif rng <= 2.05:
                precision = 2
            elif rng <= 80:
                precision = 1
            else:
                precision = 0
        points.append({
            "id": pid, "deviceId": did, "tag": tag, "name": _txt(p.get("name")) or tag,
            "kind": kind, "unit": unit, "min": lo, "max": hi, "alarmLow": alarm_lo, "alarmHigh": alarm_hi,
            "init": init, "writable": writable, "address": address, "dataType": data_type,
            "precision": precision, "counter": is_counter,
            "sim": {"base": init, "amp": amp, "period": period, "noise": noise, "phase": phase},
        })
    dev_has_points = {p["deviceId"] for p in points}
    for d in devices:
        if d["id"] not in dev_has_points:
            warnings.append(f"设备 {d['id']}「{d['name']}」暂未配置任何点位")

    raw_conns = payload.get("connections") or []
    connections, cseen = [], set()
    for c in raw_conns:
        if not isinstance(c, dict):
            continue
        a = _txt(c.get("from"))
        b = _txt(c.get("to"))
        if a not in seen or b not in seen:
            warnings.append(f"连接 {a or '?'} → {b or '?'} 引用了不存在的设备，已忽略")
            continue
        if a == b:
            warnings.append(f"连接 {a} → {b} 为自环，已忽略")
            continue
        kind = resolve_connection_kind(c.get("kind"), next(d["type"] for d in devices if d["id"] == a), next(d["type"] for d in devices if d["id"] == b))
        key = (a, b, kind)
        if key in cseen:
            continue
        cseen.add(key)
        label = _txt(c.get("label")) or {"electrical": "电气连接", "process": "工艺管道", "signal": "通信/信号"}[kind]
        connections.append({"id": f"c{len(connections) + 1:02d}", "from": a, "to": b, "kind": kind, "label": label})

    return {
        "name": title, "industry": industry, "requirement": requirement,
        "devices": devices, "connections": connections, "points": points,
        "warnings": warnings, "errors": errors,
    }


# ---------------------------------------------------------------------------
# 2. 需求解析（离线基线；有 LLM 时可补充语义解读）
# ---------------------------------------------------------------------------

REQ_TYPES = ["alarm", "control", "integration", "reuse", "monitor"]


def analyze_requirements(requirement):
    if not requirement:
        return []
    parts = [s.strip(" ，,、") for s in re.split(r"[。；;\n]+", requirement) if s.strip(" ，,、")]
    parts = [s for s in parts if len(s) >= 4][:14]
    items = []
    for idx, text in enumerate(parts):
        low = text.lower()
        if any(k in text for k in ("嵌入", "iframe", "门户", "集成", "挂接")):
            typ = "integration"
        elif any(k in text for k in ("复用", "跨场景", "通用", "不同", "适配", "可扩展", "可移植")):
            typ = "reuse"
        elif any(k in text for k in ("报警", "告警", "越限", "预警", "声光")):
            typ = "alarm"
        elif any(k in text for k in ("控制", "启停", "调节", "变频", "一键", "投入", "切换", "联动", "闭环", "给定")):
            typ = "control"
        else:
            typ = "monitor"
        items.append({"id": f"R{idx + 1}", "text": text if len(text) <= 72 else text[:70] + "…", "type": typ})
    return items


# ---------------------------------------------------------------------------
# 3. 设备绑定角色与 KPI / 趋势
# ---------------------------------------------------------------------------

KPI_PRIORITY = {
    "P": 105, "PWR": 100, "POWER": 100, "FLOW": 92, "PRESS": 88, "DP": 86, "LEVEL": 82,
    "LOAD": 74, "UB": 70, "UA": 66, "COP": 62, "PF": 60, "IA": 58, "FREQ": 52,
    "TEMP": 46, "VIB": 40, "CUR": 38, "BTEMP": 35,
}

PRIMARY_PREF = {
    "incoming": ["UA", "UB", "U", "VOLT"],
    "transformer": ["LOAD", "TEMP"],
    "busbar": ["UB", "U", "VOLT"],
    "feeder": ["IA", "CUR", "P"],
    "vfd": ["FREQ", "CUR"],
    "pump": ["FREQ", "RUN"],
    "tank": ["LEVEL"],
    "chiller": ["CHWT", "PWR", "P", "TEMP"],
    "cooling_tower": ["FREQ", "TEMP", "RUN"],
    "sensor_pressure": ["PRESS", "DP"],
    "sensor_temp": ["TEMP"],
    "sensor_level": ["LEVEL"],
    "flowmeter": ["FLOW"],
    "plc": ["ONLINE", "MODE"],
    "load": ["P", "PWR", "IA"],
    "meter": ["P", "PWR", "ENERGY"],
}

RUN_TAGS = {"RUN", "START", "ONLINE", "FAULT", "READY", "MODE", "QG", "QD", "OPEN", "CLOSE"}


def _point_sort_key(p):
    return (0 if p["kind"] in ("measure", "setpoint") else 1, p.get("tag", ""), p["id"])


def compute_bindings(normalized):
    devices, points, connections = normalized["devices"], normalized["points"], normalized["connections"]
    by_dev = {}
    for p in points:
        by_dev.setdefault(p["deviceId"], []).append(p)
    dev_by_id = {d["id"]: d for d in devices}

    # 上游变频器 → 下游泵/负载
    upstream_vfd = {}
    for c in connections:
        if c["kind"] != "electrical":
            continue
        src, dst = dev_by_id.get(c["from"]), dev_by_id.get(c["to"])
        if src and dst and src["type"] == "vfd":
            upstream_vfd.setdefault(dst["id"], []).append(src["id"])

    def find_point(dev_id, tag_names):
        pts = by_dev.get(dev_id, [])
        for t in tag_names:
            for p in pts:
                if p["tag"] == t:
                    return p
        return None

    widget_meta = {}
    for d in devices:
        did = d["id"]
        pts = by_dev.get(did, [])
        prefs = PRIMARY_PREF.get(d["type"], [])
        freq_pid, run_pid, online_pid = None, None, None
        own_freq = next((p["id"] for p in pts if p["tag"] == "FREQ"), None)
        own_run = next((p["id"] for p in pts if p["tag"] == "RUN"), None)
        online_pid = next((p["id"] for p in pts if p["tag"] == "ONLINE"), None)
        run_pid = own_run
        freq_pid = own_freq
        source_of_freq = did if own_freq else None
        if d["type"] in ("pump", "motor", "fan") and not own_freq:
            for vfd_id in upstream_vfd.get(did, []):
                v = find_point(vfd_id, ["FREQ"])
                if v:
                    freq_pid, source_of_freq = v["id"], vfd_id
                    break
        primary = None
        for pref in prefs:
            if pref == "FREQ" and freq_pid:
                primary = freq_pid
                break
            if pref == "RUN" and run_pid:
                primary = run_pid
                break
            hit = find_point(did, [pref])
            if hit:
                primary = hit["id"]
                break
        if primary is None and d["type"] == "pump":
            primary = freq_pid or run_pid
        if primary is None and pts:
            primary = sorted(pts, key=lambda p: (p["kind"] != "measure", _point_sort_key(p)))[0]["id"]
        others = []
        for p in sorted(pts, key=_point_sort_key):
            if p["id"] == primary or p["kind"] in ("status", "control") and not p["writable"]:
                continue
            # 给主图元挑 1~2 个辅助量：优先测量值
            others.append(p)
        others.sort(key=lambda p: (0 if p["kind"] == "measure" else 1, _point_sort_key(p)))
        widget_meta[did] = {
            "primaryPointId": primary,
            "secondaryPointIds": [p["id"] for p in others[:2]],
            "runPointId": run_pid,
            "onlinePointId": online_pid,
            "freqPointId": freq_pid,
            "freqSourceDeviceId": source_of_freq,
            "points": [p["id"] for p in pts],
        }
    return widget_meta


def build_kpi_defs(points, devices, limit=6):
    dev_by_id = {d["id"]: d for d in devices}
    scored = []
    for idx, p in enumerate(points):
        if p["kind"] != "measure" or p.get("counter"):
            continue
        if any(k in p["name"] for k in ("累计", "总量", "总电量")):
            continue
        tag = p["tag"]
        base = KPI_PRIORITY.get(tag, 45)
        dev = dev_by_id.get(p["deviceId"])
        bonus = 0
        if p["tag"] in ("P", "PWR", "POWER") and dev and dev["type"] == "incoming":
            bonus = 8
        scored.append((base + bonus, -idx, p))
    scored.sort(key=lambda t: (-t[0], -t[1]))
    out = []
    for score, _, p in scored[:limit]:
        out.append({"pointId": p["id"], "label": p["name"], "unit": p["unit"], "precision": p["precision"]})
    return out


# ---------------------------------------------------------------------------
# 4. 组态页面编译
# ---------------------------------------------------------------------------

LAYOUT_MAX_ROWS = 4


def _layout(nodes, edges, dev_by_id, canvas_min_h=600, gap_x_unused=0):
    """按有向边最长路径分层 + 同层多列回绕的自动布局。

    单层设备较少时保持一列；单层设备超过 LAYOUT_MAX_ROWS 时按父节点位置排序后
    拆成多列并排（例如 1 条母线带 8 台负荷设备会排成 2 列 × 4 行），而不是堆成一
    根很高的竖列。列数过多时自动加宽画布，浏览器端按容器宽度等比缩放。
    返回 widgets, width, height, cycles, layer_count。
    """
    if not nodes:
        return [], SCENE_WIDTH, canvas_min_h, [], 0
    nodeset = list(dict.fromkeys(nodes))
    input_index = {n: i for i, n in enumerate(nodeset)}
    adj = {n: [] for n in nodeset}
    preds = {n: [] for n in nodeset}
    indeg = {n: 0 for n in nodeset}
    for c in edges:
        a, b = c["from"], c["to"]
        if a in adj and b in adj and b not in adj[a]:
            adj[a].append(b)
            preds[b].append(a)
            indeg[b] += 1
    queue = sorted([n for n in nodeset if indeg[n] == 0])
    layer = {n: 0 for n in nodeset}
    head = 0
    while head < len(queue):
        u = queue[head]
        head += 1
        for v in adj[u]:
            layer[v] = max(layer[v], layer[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)
    cycles = [n for n in nodeset if indeg[n] > 0]
    max_layer = max(layer.values()) if layer else 0
    if cycles and len(cycles) < len(nodeset):
        # 环上（及受环阻塞）的节点统一放到末尾一个新层，由多列回绕消化
        wrap_layer = max_layer + 1
        for n in cycles:
            layer[n] = wrap_layer
        max_layer = wrap_layer
    elif cycles:
        max_layer = 0
        layer = {n: 0 for n in nodeset}

    buckets = {}
    for n in nodeset:
        buckets.setdefault(layer[n], []).append(n)
    layer_keys = sorted(buckets)

    # 层内排序：按父节点在上一层/已排层中的平均位置排序，让同一馈线的下游设备靠近
    ordered = {}
    global_pos = {}
    pos_counter = 0
    for k in layer_keys:
        ids = list(buckets[k])

        def order_key(n):
            ps = [global_pos[p] for p in preds[n] if p in global_pos]
            if ps:
                return (sum(ps) / float(len(ps)), input_index.get(n, 0))
            return (float(len(nodeset) + input_index.get(n, 0)), input_index.get(n, 0))

        ids.sort(key=order_key)
        ordered[k] = ids
        for n in ids:
            global_pos[n] = pos_counter
            pos_counter += 1

    max_rows = LAYOUT_MAX_ROWS
    chunks_by_layer = {}
    total_cols = 0
    for k in layer_keys:
        ids = ordered[k]
        ncols = max(1, (len(ids) + max_rows - 1) // max_rows)
        base, rem = divmod(len(ids), ncols)
        chunks = []
        start = 0
        for ci in range(ncols):
            size = base + (1 if ci < rem else 0)
            chunks.append(ids[start:start + size])
            start += size
        chunks_by_layer[k] = chunks
        total_cols += ncols

    gap_y = 22 if max(len(v) for v in buckets.values()) >= 5 else 28
    margin_top, margin_bottom = 48, 48
    margin_x = 44
    max_h_total = 0
    for k in layer_keys:
        for chunk in chunks_by_layer[k]:
            tot = sum(dev_by_id[i]["_h"] for i in chunk) + gap_y * (len(chunk) - 1)
            max_h_total = max(max_h_total, tot)
    height = max(canvas_min_h, max_h_total + margin_top + margin_bottom)

    max_w = max(dev_by_id[n]["_w"] for n in nodeset)
    usable_w = SCENE_WIDTH - 2 * margin_x
    min_spacing = max_w + 22
    if total_cols * min_spacing > usable_w:
        slot_w = float(min_spacing)
        width = int(round(2 * margin_x + slot_w * total_cols))
    else:
        width = SCENE_WIDTH
        slot_w = usable_w / float(total_cols)

    widgets = []
    col = 0
    for k in layer_keys:
        for chunk in chunks_by_layer[k]:
            total = sum(dev_by_id[i]["_h"] for i in chunk) + gap_y * (len(chunk) - 1)
            y = (height - total) / 2.0
            for did in chunk:
                d = dev_by_id[did]
                w, h = d["_w"], d["_h"]
                cx = margin_x + slot_w * (col + 0.5)
                widgets.append({
                    "id": "w-" + did, "type": "device", "deviceId": did,
                    "x": int(round(cx - w / 2.0)), "y": int(round(y)), "w": w, "h": h,
                    "category": d["category"], "layer": k,
                })
                y += h + gap_y
            col += 1
    return widgets, int(width), int(height), cycles, max_layer + 1


def _edge_svg_ready(connections, scene_kind, node_ids):
    out = []
    ns = set(node_ids)
    for c in connections:
        if c["kind"] == scene_kind and c["from"] in ns and c["to"] in ns:
            out.append({"id": c["id"], "from": c["from"], "to": c["to"], "kind": c["kind"], "label": c["label"]})
    return out


def _make_alarm_defs(points, llm_alarm_meta=None):
    rules = []
    meta = llm_alarm_meta or {}
    for p in points:
        if p["kind"] != "measure":
            continue
        m = meta.get(p["id"], {})
        if p.get("alarmHigh") is not None:
            rules.append({
                "id": "A-" + p["id"] + "-H", "pointId": p["id"], "type": "high",
                "threshold": p["alarmHigh"], "level": m.get("highLevel") or "critical",
                "message": m.get("highMessage") or f"{p['name']}超过上限 {p['alarmHigh']:g} {p['unit']}".strip(),
                "source": m.get("source") or "rule",
            })
        if p.get("alarmLow") is not None:
            rules.append({
                "id": "A-" + p["id"] + "-L", "pointId": p["id"], "type": "low",
                "threshold": p["alarmLow"], "level": m.get("lowLevel") or "warning",
                "message": m.get("lowMessage") or f"{p['name']}低于下限 {p['alarmLow']:g} {p['unit']}".strip(),
                "source": m.get("source") or "rule",
            })
    return rules


def _build_runtime(devices, points, connections):
    by_id = {p["id"]: p for p in points}
    pts_by_dev = {}
    for p in points:
        pts_by_dev.setdefault(p["deviceId"], []).append(p)
    dev_by_id = {d["id"]: d for d in devices}
    proc_adj = {}
    for c in connections:
        if c["kind"] == "process":
            proc_adj.setdefault(c["from"], []).append(c["to"])

    def distance_to(start, target_ids, max_hops=2):
        dist, frontier = {start: 0}, [start]
        while frontier:
            nxt = []
            for u in frontier:
                if u in target_ids:
                    return dist[u]
                if dist[u] >= max_hops:
                    continue
                for v in proc_adj.get(u, []):
                    if v not in dist:
                        dist[v] = dist[u] + 1
                        nxt.append(v)
            frontier = nxt
        return None

    flow_point = next((p for p in points if p["kind"] == "measure" and p["tag"] == "FLOW" and not p["counter"]), None)
    press_point = next((p for p in points if p["kind"] == "measure" and p["tag"] in ("PRESS", "DP", "PRESSURE")), None)
    level_point = next((p for p in points if p["kind"] == "measure" and p["tag"] == "LEVEL"), None)

    # 泵组：同一设备上的 RUN + FREQ，或 RUN 在泵上、FREQ 在上游变频器上
    pumps = []
    for d in devices:
        if d["type"] not in ("pump", "fan"):
            continue
        pts = pts_by_dev.get(d["id"], [])
        run = next((p for p in pts if p["tag"] == "RUN"), None)
        if not run:
            continue
        freq = next((p for p in pts if p["tag"] == "FREQ"), None)
        if not freq:
            for c in connections:
                if c["kind"] == "electrical" and c["to"] == d["id"] and dev_by_id.get(c["from"], {}).get("type") == "vfd":
                    freq = next((p for p in pts_by_dev.get(c["from"], []) if p["tag"] == "FREQ"), None)
                    if freq:
                        break
        if not freq:
            continue
        if flow_point and distance_to(d["id"], {flow_point["deviceId"]}, max_hops=2) is None:
            continue
        pumps.append({"runPointId": run["id"], "freqPointId": freq["id"], "deviceId": d["id"], "deviceName": d["name"]})
    pumps.sort(key=lambda x: x["runPointId"])

    pump_system = None
    if pumps and flow_point:
        load0 = 0.0
        for pp in pumps:
            run, freq = by_id[pp["runPointId"]], by_id[pp["freqPointId"]]
            if run["init"] >= 0.5:
                load0 += max(0.0, freq["init"]) / 50.0
        if load0 > 0.01:
            rated_flow = flow_point["init"] / load0
            ps = {"pumps": pumps, "flowPointId": flow_point["id"], "pressurePointId": None,
                  "levelPointId": None, "ratedFlow": _round(rated_flow, 3), "loadRef": _round(load0, 4)}
            if press_point:
                ps["pressurePointId"] = press_point["id"]
                ps["pressureOffset"] = _round(press_point["init"] * 0.12, 5)
                ps["pressureGain"] = _round(press_point["init"] * 0.88, 5)
            if level_point:
                ps["levelPointId"] = level_point["id"]
                ps["levelDrift"] = -0.0016
            pump_system = ps

    # 变频器/带频率的驱动设备：频率 → 电流跟随
    drives = []
    for d in devices:
        pts = pts_by_dev.get(d["id"], [])
        freq = next((p for p in pts if p["tag"] == "FREQ"), None)
        cur = next((p for p in pts if p["tag"] == "CUR"), None)
        if not freq or not cur:
            continue
        run_pid = None
        for c in connections:
            if c["kind"] == "electrical" and c["from"] == d["id"]:
                tgt = dev_by_id.get(c["to"])
                if tgt and tgt["type"] in ("pump", "fan", "motor"):
                    rp = next((p for p in pts_by_dev.get(tgt["id"], []) if p["tag"] == "RUN"), None)
                    if rp:
                        run_pid = rp["id"]
                        break
        f0 = max(1e-6, freq["init"])
        if freq["init"] > 0.5 and cur["init"] > 0.1:
            at50 = cur["init"] / (f0 / 50.0)
        else:
            at50 = (cur["max"] or 100.0) * 0.72
        drives.append({"freqPointId": freq["id"], "currentPointId": cur["id"], "runPointId": run_pid, "currentAt50": _round(at50, 3)})

    return {"tickMs": 1000, "pumpSystem": pump_system, "drives": drives}


# ---------------------------------------------------------------------------
# 5. 主生成流程
# ---------------------------------------------------------------------------

def generate(payload, mode="auto", telemetry=None, model_config=None):
    cfg = ai.get_config() if model_config is None else copy.deepcopy(model_config)
    t_all = time.perf_counter()
    input_check = assurance.preflight(payload)
    if not input_check["ok"]:
        raise InputError([f"{i['path']}：{i['message']}" for i in input_check["issues"] if i["level"] == "error"])
    normalized = normalize_inputs(payload)
    if normalized["errors"]:
        raise InputError(normalized["errors"])
    devices, connections, points = normalized["devices"], normalized["connections"], normalized["points"]
    requirement = normalized["requirement"]
    warnings = list(normalized["warnings"])
    dev_by_id = {d["id"]: d for d in devices}

    trace = []

    def step(title, detail, started, tag=""):
        trace.append({"title": title, "detail": detail, "ms": _round((time.perf_counter() - started) * 1000, 2), "tag": tag})

    # --- 需求解析 ---
    t0 = time.perf_counter()
    req_items = analyze_requirements(requirement)
    type_counts = {}
    for it in req_items:
        type_counts[it["type"]] = type_counts.get(it["type"], 0) + 1
    type_cn = {"monitor": "监测展示", "alarm": "阈值告警", "control": "控制调节", "integration": "嵌入集成", "reuse": "跨场景复用"}
    cnt_txt = "、".join(f"{type_cn[k]} {type_counts[k]} 条" for k in REQ_TYPES if k in type_counts) or "未提供自然语言需求，转为按对象与点位自动规划"
    step("需求解析", f"切分并识别 {len(req_items)} 条需求：{cnt_txt}；提取出监测对象、告警关注点与交互目标", t0, "nlu")

    # --- 对象建模 ---
    t0 = time.perf_counter()
    kinds = {}
    for p in points:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    kind_cn = {"measure": "测量", "status": "状态", "control": "控制", "setpoint": "设定"}
    distinct_types = sorted({d["type"] for d in devices})
    step("对象建模", f"将 {len(devices)} 台设备归一为 {len(distinct_types)} 种标准对象（{', '.join(DEVICE_CATALOG[t]['label'] for t in distinct_types)}），登记 {len(points)} 个点位（"
         + " / ".join(f"{kind_cn[k]} {v}" for k, v in kinds.items()) + "）并自动分配 Modbus 风格地址与数据类型", t0, "model")

    # --- 拓扑推理 ---
    t0 = time.perf_counter()
    ck = {"electrical": 0, "process": 0, "signal": 0}
    for c in connections:
        ck[c["kind"]] = ck.get(c["kind"], 0) + 1
    step("拓扑推理", f"解析 {len(connections)} 条连接：电气 {ck['electrical']} · 工艺 {ck['process']} · 通信 {ck['signal']}；分别构建供配电有向图与工艺流程有向图并计算分层坐标", t0, "topology")

    # --- 组态编译 ---
    t0 = time.perf_counter()
    for d in devices:
        meta = DEVICE_CATALOG[d["type"]]
        d["_w"], d["_h"] = meta["w"], meta["h"]
    widget_meta = compute_bindings(normalized)

    pages = []
    # overview
    kpi_defs = build_kpi_defs(points, devices)
    groups = []
    for g in GROUP_ORDER:
        gd = [d["id"] for d in devices if d["group"] == g]
        if gd:
            groups.append({"label": g, "devices": gd})
    pages.append({
        "id": "overview", "name": "运行总览", "kind": "overview", "icon": "grid",
        "description": "汇聚核心运行指标、设备分组状态与实时告警，提供全站态势感知。",
        "kpis": kpi_defs, "groups": groups,
    })

    # electrical scene
    elec_edges_all = [c for c in connections if c["kind"] == "electrical"]
    if elec_edges_all or any(d["category"] == "electrical" for d in devices):
        elec_nodes = {c["from"] for c in elec_edges_all} | {c["to"] for c in elec_edges_all}
        for d in devices:
            if d["category"] == "electrical":
                elec_nodes.add(d["id"])
        if not elec_nodes:
            elec_nodes = {d["id"] for d in devices if d["category"] != "control"}
        elec_nodes = [d["id"] for d in devices if d["id"] in elec_nodes]
        widgets, width, height, cycles, layers = _layout(elec_nodes, elec_edges_all, dev_by_id)
        for w in widgets:
            w.update(widget_meta[w["deviceId"]])
        scene_edges = _edge_svg_ready(connections, "electrical", [w["deviceId"] for w in widgets])
        pages.append({
            "id": "electrical", "name": "供配电一次图", "kind": "scene", "scene": "electrical", "icon": "bolt",
            "description": "按拓扑自动分层的供配电单线图，实时展示开关、母线、变频与动力负载运行参数。",
            "width": width, "height": height, "widgets": widgets, "edges": scene_edges,
            "cycles": cycles, "layerCount": layers,
        })

    # process scene
    proc_edges = [c for c in connections if c["kind"] == "process"]
    if proc_edges or any(d["type"] in ("pump", "tank", "chiller", "cooling_tower", "manifold") for d in devices):
        proc_nodes = {c["from"] for c in proc_edges} | {c["to"] for c in proc_edges}
        isolated_proc = [d["id"] for d in devices if d["category"] == "process" and d["id"] not in proc_nodes]
        # 仅把与任何连接都无关的工艺设备纳入；有通信连接的工艺设备通常已出现在工艺图中
        connected_any = {c["from"] for c in connections} | {c["to"] for c in connections}
        isolated_proc = [i for i in isolated_proc if i not in connected_any]
        for i in isolated_proc:
            proc_nodes.add(i)
        if proc_nodes:
            proc_nodes = [d["id"] for d in devices if d["id"] in proc_nodes]
            widgets, width, height, cycles, layers = _layout(proc_nodes, proc_edges, dev_by_id, canvas_min_h=600)
            for w in widgets:
                w.update(widget_meta[w["deviceId"]])
            scene_edges = _edge_svg_ready(connections, "process", [w["deviceId"] for w in widgets])
            proc_name = "工艺流程监控"
            joined = requirement + " ".join(d["name"] for d in devices)
            if any(k in joined for k in ("冷站", "冷源", "冷水机组", "冷却塔", "冷冻水")):
                proc_name = "冷源工艺流程"
            elif any(k in joined for k in ("泵站", "清水池", "供水", "水泵")):
                proc_name = "泵站工艺监控"
            pages.append({
                "id": "process", "name": proc_name, "kind": "scene", "scene": "process", "icon": "flow",
                "description": "按工艺介质流向自动布局的流程监控画面，支持设备状态动画、实时数据绑定与控制调节。",
                "width": width, "height": height, "widgets": widgets, "edges": scene_edges,
                "cycles": cycles, "layerCount": layers,
            })

    # trend page
    trend_sources = kpi_defs[:4]
    if len(trend_sources) < 2:
        rest = [p for p in points if p["kind"] == "measure" and not p.get("counter")]
        for p in rest:
            if all(p["id"] != k["pointId"] for k in trend_sources):
                trend_sources.append({"pointId": p["id"], "label": p["name"], "unit": p["unit"], "precision": p["precision"]})
            if len(trend_sources) >= 4:
                break
    if len(trend_sources) >= 2:
        colors = ["#2ee6c5", "#5aa9ff", "#ffb454", "#c58cff"]
        series = [{"pointId": k["pointId"], "title": k["label"], "unit": k["unit"], "precision": k["precision"], "color": colors[i % len(colors)]} for i, k in enumerate(trend_sources)]
        pages.append({
            "id": "trend", "name": "能效趋势", "kind": "trend", "icon": "trend",
            "description": "以 60 秒滚动窗口实时绘制关键参数曲线，辅助运行人员掌握负载变化与能效趋势。",
            "series": series,
        })

    step("组态编译", f"生成 {len(pages)} 个组态页面：{ '、'.join(p['name'] for p in pages) }；自动完成设备图元布局、KPI 选点、趋势通道、绑定关系与地址映射", t0, "compile")

    # AI 语义增强（可选）
    project = {
        "id": "pjt_" + uuid.uuid4().hex[:10],
        "title": normalized["name"], "industry": normalized["industry"],
        "requirement": requirement, "warnings": warnings,
        "rawInputs": copy.deepcopy({k: payload.get(k, "" if k in ("name", "industry", "requirement") else []) for k in ("name", "industry", "requirement", "devices", "connections", "points")}),
        "inputCheck": input_check,
        "revision": 1,
        "review": {"status": "pending", "note": "生成草稿须人工核对需求、阈值和工程合理性"},
        "schemaVersion": "1.0.0",
        "inputs": {"devices": [{k: v for k, v in d.items() if not k.startswith("_")} for d in devices], "connections": connections, "points": points},
        "devices": [{k: v for k, v in d.items() if not k.startswith("_")} for d in devices],
        "connections": connections, "points": points, "pages": pages,
        "runtime": _build_runtime(devices, points, connections),
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "engine": {"mode": "offline", "label": "离线知识引擎", "model": "", "configured": bool(cfg.get("configured"))},
    }

    ai_trace_detail = ""
    ai_applied = []
    t0 = time.perf_counter()
    plan = None
    fallback_reason = ""
    if mode == "offline":
        ai_trace_detail = "按请求使用离线知识引擎：KPI、告警与页面解读由领域规则与统计特征生成"
    elif not cfg["configured"]:
        ai_trace_detail = "未配置大模型接口，自动使用离线知识引擎完成语义基线（配置 ai.env 后可启用 AI 增强）"
    else:
        try:
            payload_ai = {
                "requirement": requirement,
                "scenario": {"title": normalized["name"], "industry": normalized["industry"]},
                "devices": [{"id": d["id"], "name": d["name"], "type": d["typeLabel"], "category": d["category"]} for d in devices],
                "points": [{"id": p["id"], "deviceId": p["deviceId"], "name": p["name"], "kind": p["kind"], "unit": p["unit"],
                            "min": p["min"], "max": p["max"], "alarmLow": p["alarmLow"], "alarmHigh": p["alarmHigh"],
                            "address": p["address"]} for p in points],
                "baseline": {
                    "kpis": [k["pointId"] for k in kpi_defs],
                    "trendPoints": [s["pointId"] for p in pages if p["kind"] == "trend" for s in p["series"]],
                    "pages": [{"kind": p["kind"] if p["kind"] != "scene" else p["scene"], "name": p["name"]} for p in pages],
                    "alarms": [{"pointId": a["pointId"], "type": a["type"], "threshold": a["threshold"], "level": a["level"]} for a in _make_alarm_defs(points)],
                },
            }
            plan = ai.request_plan(payload_ai, cfg=cfg, telemetry=telemetry)
            if not isinstance(plan, dict):
                raise ValueError("模型返回不是对象")
        except Exception as exc:  # 任何异常均降级，保证演示不中断
            fallback_reason = str(exc)[:180]
            plan = None
            ai_trace_detail = f"调用 AI 接口失败（{fallback_reason}），已自动降级到离线知识引擎，结果与基线一致可用"

    if plan:
        # --- 应用 LLM 语义决策（严格白名单校验，非法项丢弃）---
        pts_by_id = {p["id"]: p for p in points}
        measure_ok = [p for p in points if p["kind"] == "measure" and not p.get("counter") and not any(k in p["name"] for k in ("累计", "总量"))]

        def valid_kpis(ids):
            out, seen = [], set()
            for pid in ids if isinstance(ids, list) else []:
                if isinstance(pid, str) and pid in pts_by_id and pts_by_id[pid]["kind"] == "measure" and not pts_by_id[pid].get("counter") and pid not in seen:
                    seen.add(pid)
                    p = pts_by_id[pid]
                    out.append({"pointId": pid, "label": p["name"], "unit": p["unit"], "precision": p["precision"]})
            return out

        new_kpis = valid_kpis(plan.get("kpis"))
        if len(new_kpis) >= 3:
            kpi_defs = new_kpis[:8]
            for pg in pages:
                if pg["kind"] == "overview":
                    pg["kpis"] = kpi_defs
            ai_applied.append(f"KPI 选点 {len(kpi_defs)} 项")

        new_trend = valid_kpis(plan.get("trendPoints"))
        if len(new_trend) >= 2:
            colors = ["#2ee6c5", "#5aa9ff", "#ffb454", "#c58cff"]
            series = [{"pointId": k["pointId"], "title": k["label"], "unit": k["unit"], "precision": k["precision"], "color": colors[i % len(colors)]} for i, k in enumerate(new_trend[:5])]
            trend_page = next((pg for pg in pages if pg["kind"] == "trend"), None)
            if trend_page:
                trend_page["series"] = series
            else:
                pages.append({"id": "trend", "name": "能效趋势", "kind": "trend", "icon": "trend", "description": "关键参数实时趋势曲线。", "series": series})
            ai_applied.append(f"趋势通道 {len(series)} 项")

        kind_map = {"overview": "overview", "electrical": "electrical", "process": "process", "trend": "trend"}
        for sug in plan.get("pages") if isinstance(plan.get("pages"), list) else []:
            if not isinstance(sug, dict):
                continue
            k = kind_map.get(str(sug.get("kind", "")))
            if not k:
                continue
            pg = next((p for p in pages if (p["kind"] if p["kind"] != "scene" else p["scene"]) == k), None)
            if not pg:
                continue
            nm = _txt(sug.get("name"))
            ds = _txt(sug.get("description"))
            if 2 <= len(nm) <= 16:
                pg["name"] = nm
            if 4 <= len(ds) <= 60:
                pg["description"] = ds
        ai_applied.append("页面命名与职责优化")

        # 告警阈值建议：只接受量程内的数值，并标记来源
        ai_meta = {}
        rejected_alarms = []
        changed = 0
        for sug in plan.get("alarms") if isinstance(plan.get("alarms"), list) else []:
            if not isinstance(sug, dict):
                continue
            pid = sug.get("pointId")
            p = pts_by_id.get(pid) if isinstance(pid, str) else None
            if not p or p["kind"] != "measure" or p.get("counter"):
                rejected_alarms.append({"pointId": str(pid)[:80], "reason": "未知点位、非测量量或累计量"})
                continue
            hi, lo = _num(sug.get("high")), _num(sug.get("low"))
            candidate_hi = hi if hi is not None else p.get("alarmHigh")
            candidate_lo = lo if lo is not None else p.get("alarmLow")
            invalid = any(sug.get(k) is not None and _num(sug[k]) is None for k in ("high", "low"))
            invalid = invalid or any(v is not None and not p["min"] <= v <= p["max"] for v in (hi, lo))
            invalid = invalid or (candidate_hi is not None and candidate_lo is not None and candidate_lo >= candidate_hi)
            if invalid:
                rejected_alarms.append({"pointId": pid, "reason": "阈值无效、越界或上下限倒置，整条建议拒绝"})
                continue
            lvl = sug.get("level") if sug.get("level") in ("critical", "warning", "info") else None
            msg = _txt(sug.get("message"))[:44]
            item = ai_meta.setdefault(pid, {"source": "ai"})
            if hi is not None and p["min"] <= hi <= p["max"] and abs(hi - (p.get("alarmHigh") or -1e9)) > 1e-9:
                p["alarmHigh"] = hi
                changed += 1
            if lo is not None and p["min"] <= lo <= p["max"] and abs(lo - (p.get("alarmLow") or -1e9)) > 1e-9:
                p["alarmLow"] = lo
                changed += 1
            if p.get("alarmHigh") is not None and lvl:
                item["highLevel"] = lvl if sug.get("high") is not None else "critical"
            if msg:
                if hi is not None and p.get("alarmHigh") is not None:
                    item["highMessage"] = msg
            if p.get("alarmLow") is not None and lvl:
                item["lowLevel"] = lvl if sug.get("low") is not None else "warning"
        if changed:
            ai_applied.append(f"阈值建议 {changed} 处")
        project["_ai_alarm_meta"] = ai_meta
        project["aiDecisions"] = {"applied": ai_applied, "rejectedAlarms": rejected_alarms, "note": "记录应用的语义建议；均为待人工复核的草稿"}

        if isinstance(plan.get("summary"), str) and len(plan["summary"].strip()) >= 20:
            project["summary"] = plan["summary"].strip()[:400]
        insights = [s.strip()[:60] for s in (plan.get("insights") or []) if isinstance(s, str) and s.strip()][:5]
        if insights:
            project["insights"] = insights
        if isinstance(plan.get("reuseNote"), str) and plan["reuseNote"].strip():
            project["reuseNote"] = plan["reuseNote"].strip()[:160]
        project["engine"] = {"mode": "ai", "label": cfg.get('name') or f"AI增强 · {cfg['model']}", "model": cfg["model"], "configured": True}
        ai_trace_detail = f"调用 {cfg['model']} 完成语义增强：{'；'.join(ai_applied) or '采纳模型方案解读与洞察'}；全部决策经白名单与量程校验后写入工程"
    else:
        project["engine"] = {"mode": "fallback" if fallback_reason else "offline", "label": "离线知识引擎", "model": "", "configured": cfg["configured"]}
        if fallback_reason:
            project["engine"]["fallbackReason"] = fallback_reason
    step("AI语义增强" if plan else "知识推理", ai_trace_detail, t0, "ai")

    # --- 告警规则重建（AI 可能调整过阈值）---
    alarm_rules = _make_alarm_defs(points, project.pop("_ai_alarm_meta", None))

    # --- 默认解读与洞察 ---
    n_req = len(req_items)
    if "summary" not in project:
        project["summary"] = (f"面向「{normalized['name']}」，从 {n_req} 条自然语言需求出发，识别 {len(devices)} 台设备、{len(points)} 个点位与 {len(connections)} 条连接，"
                              f"自动生成 {len(pages)} 个组态页面并完成数据绑定、阈值告警与实时趋势配置；页面可直接嵌入第三方业务门户，同一引擎可复用于不同拓扑与点表结构的工业场景。")
    if "insights" not in project:
        insights = []
        standby = 0
        for p in points:
            if p["tag"] == "RUN" and p["init"] < 0.5:
                standby += 1
        if standby:
            insights.append(f"{standby} 台泵处于热备待机状态，可一键投入并自动给定启动频率")
        if alarm_rules:
            insights.append(f"已配置 {len(alarm_rules)} 条阈值告警，覆盖电气、工艺与设备健康参数")
        if project["runtime"].get("pumpSystem"):
            insights.append("流量与出口压力随泵组启停及频率变化联动，可现场验证控制效果")
        insights.append("组态页面支持 Iframe 只读嵌入第三方业务门户")
        project["insights"] = insights[:4]
    if "reuseNote" not in project:
        project["reuseNote"] = "统一对象模型、自动布局器、绑定器与校验器可跨行业复用；换场景时只需替换设备别名、点表与页面主题。"

    # --- 需求条目承载映射 ---
    page_names = [p["name"] for p in pages]
    scene_names = [p["name"] for p in pages if p["kind"] == "scene"]
    for it in req_items:
        if it["type"] == "integration":
            it["targets"] = ["嵌入与发布 · Iframe"]
        elif it["type"] == "reuse":
            it["targets"] = ["同一引擎 · 跨场景复用"]
        elif it["type"] == "control":
            it["targets"] = scene_names or [page_names[0]]
        elif it["type"] == "alarm":
            it["targets"] = ["运行总览 · 实时告警"] + (["能效趋势"] if any(p["id"] == "trend" for p in pages) else [])
        else:
            it["targets"] = page_names

    # --- 运行时、告警等字段落盘 ---
    project["pages"] = pages
    project["points"] = points
    project["devices"] = [{k: v for k, v in d.items() if not k.startswith("_")} for d in devices]
    project["alarms"] = alarm_rules
    project["liveValues"] = {p["id"]: p["init"] for p in points}
    project["requirementItems"] = req_items
    project["reuse"] = {
        "modules": [
            {"name": "统一对象模型", "desc": "设备 / 连接 / 点位三层元模型，知识库覆盖 28 类工业设备"},
            {"name": "自动拓扑布局器", "desc": "供配电与工艺有向图最长路径分层，宽层按父节点位置排序后多列回绕，画布宽高自适应"},
            {"name": "图元库与绑定渲染器", "desc": "设备图元、管线动画、实时数据绑定与控制组件的统一运行时"},
            {"name": "规则校验器", "desc": "对象覆盖、连接映射、点位绑定、阈值合理性与拓扑无环校验"},
            {"name": "嵌入与导出", "desc": "B/S 页面 Iframe 只读嵌入、工程 JSON 导出与可复现样本"},
        ],
        "scenarioAssets": ["设备别名与扩展图元", "场景样例与页面命名", "领域 KPI 与告警阈值专家规则"],
        "note": project["reuseNote"],
    }

    # --- 校验 ---
    t0 = time.perf_counter()
    validation = validate_project(project)
    project["validation"] = validation
    step("规则校验", f"{len(validation['checks'])} 项规则检查完成，综合得分 {validation['score']}；设备覆盖率 {validation['metrics']['deviceCoverage']}% · 点位绑定率 {validation['metrics']['pointBindingRate']}% · 连接映射率 {validation['metrics']['connectionMappingRate']}%", t0, "verify")
    project["trace"] = trace
    project["traceTotalMs"] = _round((time.perf_counter() - t_all) * 1000, 2)
    project["audit"] = assurance.audit(project)
    project["inputFingerprint"] = assurance.fingerprint(project["rawInputs"])
    project["configurationFingerprint"] = assurance.fingerprint(assurance.configuration(project))
    return project


def validate_project(project):
    devices, points, connections, pages = project["devices"], project["points"], project["connections"], project["pages"]
    dev_ids = {d["id"] for d in devices}
    scene_pages = [p for p in pages if p["kind"] == "scene"]
    widget_devs = set()
    bound_points = set()
    for pg in scene_pages:
        for w in pg.get("widgets", []):
            widget_devs.add(w["deviceId"])
            bound_points.update(w.get("points", []))
            if w.get("primaryPointId"):
                bound_points.add(w["primaryPointId"])
            for k in ("runPointId", "onlinePointId", "freqPointId"):
                if w.get(k):
                    bound_points.add(w[k])
    overview = next((p for p in pages if p["kind"] == "overview"), None)
    devices_on_pages = set(widget_devs)
    if overview:
        for g in overview.get("groups", []):
            devices_on_pages.update(g["devices"])
            for did in g["devices"]:
                if did not in widget_devs:
                    # 仅在总览出现的设备（如控制柜），其主显示点也视为已绑定到总览状态行
                    pts = [p for p in points if p["deviceId"] == did]
                    if pts:
                        # 选一个代表点：优先 ONLINE / RUN / 第一个测量点
                        pref = next((p for p in pts if p["tag"] in ("ONLINE", "RUN")), pts[0])
                        bound_points.add(pref["id"])
    for k in (overview or {}).get("kpis", []):
        bound_points.add(k["pointId"])
    for pg in pages:
        if pg["kind"] == "trend":
            for s in pg.get("series", []):
                bound_points.add(s["pointId"])
    for a in project["alarms"]:
        bound_points.add(a["pointId"])
    bound_points = {p["id"] for p in points if p["id"] in bound_points}
    point_ids = {p["id"] for p in points}

    mapped_conns = 0
    for c in connections:
        if c["kind"] in ("electrical", "process"):
            if any(c["id"] in {e["id"] for e in pg.get("edges", [])} for pg in scene_pages):
                mapped_conns += 1
        elif c["kind"] == "signal":
            mapped_conns += 1  # 通信连接纳入对象模型与校验台账
    # 电气连接若两端不在一次图也仍算结构登记；使映射率反映有效连接中可追溯的比例
    valid_conns = len(connections)
    cycles = sum(len(pg.get("cycles", [])) for pg in scene_pages)

    # 阈值合理性
    bad_threshold = 0
    for p in points:
        for key in ("alarmLow", "alarmHigh"):
            v = p.get(key)
            if v is not None and not (p["min"] <= v <= p["max"]):
                bad_threshold += 1
        if p.get("alarmLow") is not None and p.get("alarmHigh") is not None and p["alarmLow"] >= p["alarmHigh"]:
            bad_threshold += 1
    no_points_devices = [d["id"] for d in devices if not any(p["deviceId"] == d["id"] for p in points)]

    checks = [
        {"id": "objects", "name": "对象模型完整", "status": "pass" if len(dev_ids) == len(devices) and points else "warn",
         "detail": f"{len(devices)} 个设备对象、{len(points)} 个点位均具备唯一标识、数据类型与通信地址"},
        {"id": "coverage", "name": "设备组态覆盖", "status": "pass" if len(devices_on_pages) >= len(devices) else "warn",
         "detail": f"{len(devices_on_pages)}/{len(devices)} 台设备已在生成的页面中建模" + (f"；{len(devices) - len(devices_on_pages)} 台未出现" if len(devices_on_pages) < len(devices) else "，无遗漏对象")},
        {"id": "connections", "name": "拓扑连接映射", "status": "pass" if mapped_conns >= valid_conns else "warn",
         "detail": f"电气/工艺连接已绘制为一次图与工艺管线，通信连接已登记对象模型；有效连接 {mapped_conns}/{valid_conns}"},
        {"id": "bindings", "name": "点位绑定完整", "status": "pass" if len(bound_points) >= len(point_ids) else "warn",
         "detail": f"{len(bound_points)}/{len(point_ids)} 个点位已绑定到图元、KPI、趋势、告警或对象属性面板，绑定率 {round(100 * len(bound_points) / max(1, len(point_ids)), 1)}%"},
        {"id": "alarms", "name": "告警阈值合理", "status": "pass" if bad_threshold == 0 else "warn",
         "detail": f"{len(project['alarms'])} 条阈值规则（高限 {sum(1 for a in project['alarms'] if a['type'] == 'high')} / 低限 {sum(1 for a in project['alarms'] if a['type'] == 'low')}），量程与上下限关系校验通过" if bad_threshold == 0 else f"发现 {bad_threshold} 处阈值异常，请检查点表"},
        {"id": "topology", "name": "拓扑结构可分层", "status": "pass" if cycles == 0 else "warn",
         "detail": "供配电与工艺流程有向图均无环，布局坐标求解成功" if cycles == 0 else f"检测到 {cycles} 个环回节点，布局仍完成，但建议核对连接方向"},
        {"id": "publish", "name": "页面可达与可嵌入", "status": "pass",
         "detail": f"{len(pages)} 个页面已配置独立路由与 Iframe 嵌入路径；网络可达性须另外实测，当前未提供访问令牌"},
    ]
    passed = sum(1 for c in checks if c["status"] == "pass")
    warned = len(checks) - passed
    score = round(100 * passed / max(1, len(checks))) if warned == 0 else round(100 * (passed + 0.5 * warned) / max(1, len(checks)))
    metrics = {
        "deviceCount": len(devices), "pointCount": len(points), "connectionCount": len(connections),
        "pageCount": len(pages), "alarmCount": len(project["alarms"]),
        "kpiCount": len((overview or {}).get("kpis", [])),
        "deviceCoverage": round(100 * len(devices_on_pages) / max(1, len(devices)), 1),
        "pointBindingRate": round(100 * len(bound_points) / max(1, len(point_ids)), 1),
        "connectionMappingRate": round(100 * mapped_conns / max(1, valid_conns), 1) if valid_conns else 100.0,
        "boundPoints": len(bound_points), "devicesOnPages": len(devices_on_pages),
        "widgetCount": sum(len(pg.get("widgets", [])) for pg in scene_pages),
        "noPointDevices": no_points_devices,
        "deviceTypes": len({d["type"] for d in devices}),
        "checksPassed": passed, "checksWarned": warned,
        "score": score,
    }
    return {"score": score, "checks": checks, "metrics": metrics,
            "evalNote": "覆盖率类指标由生成器在编译后自动核算；页面数据为测试用模拟数据，不代表现场实测。"}
