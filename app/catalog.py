# -*- coding: utf-8 -*-
"""设备语义知识库：类型目录、别名归一、分类与图元尺寸。

本文件是“对象模型”的领域知识层。新增行业时，只需补充设备类型别名；
页面布局、绑定、校验与渲染均由同一套引擎自动完成。
"""

DEVICE_CATALOG = {
    # ---- 供配电类 ----
    "incoming":   {"label": "进线柜",       "category": "electrical", "group": "供配电系统", "w": 166, "h": 104},
    "transformer": {"label": "变压器",      "category": "electrical", "group": "供配电系统", "w": 166, "h": 104},
    "busbar":     {"label": "母线",         "category": "electrical", "group": "供配电系统", "w": 166, "h": 92},
    "feeder":     {"label": "馈线柜",       "category": "electrical", "group": "供配电系统", "w": 166, "h": 92},
    "vfd":        {"label": "变频器",       "category": "electrical", "group": "供配电系统", "w": 166, "h": 104},
    "load":       {"label": "用电负载",     "category": "electrical", "group": "用电负载",   "w": 162, "h": 88},
    "generator":  {"label": "柴油发电机",   "category": "electrical", "group": "供配电系统", "w": 166, "h": 104},
    "ats":        {"label": "双电源切换装置", "category": "electrical", "group": "供配电系统", "w": 166, "h": 104},
    "ups":        {"label": "UPS不间断电源", "category": "electrical", "group": "供配电系统", "w": 166, "h": 104},
    "pv":         {"label": "光伏阵列",     "category": "electrical", "group": "新能源系统", "w": 166, "h": 104},
    "inverter":   {"label": "光伏逆变器",   "category": "electrical", "group": "新能源系统", "w": 166, "h": 104},
    "storage":    {"label": "储能电池舱",   "category": "electrical", "group": "新能源系统", "w": 166, "h": 104},
    "meter":      {"label": "多功能电表",   "category": "electrical", "group": "计量仪表",   "w": 160, "h": 100},
    # ---- 工艺设备类 ----
    "pump":       {"label": "水泵",         "category": "process",    "group": "动力设备",   "w": 170, "h": 116},
    "tank":       {"label": "水池/储罐",    "category": "process",    "group": "水系统",     "w": 176, "h": 150},
    "manifold":   {"label": "汇管/分集水器", "category": "process",    "group": "水系统",     "w": 132, "h": 92},
    "chiller":    {"label": "冷水机组",     "category": "process",    "group": "冷源系统",   "w": 172, "h": 118},
    "cooling_tower": {"label": "冷却塔",    "category": "process",    "group": "冷却系统",   "w": 164, "h": 124},
    "valve":      {"label": "电动调节阀",   "category": "process",    "group": "工艺管路",   "w": 160, "h": 100},
    "fan":        {"label": "风机",         "category": "process",    "group": "通风设备",   "w": 168, "h": 112},
    "motor":      {"label": "电动机",       "category": "process",    "group": "动力设备",   "w": 166, "h": 110},
    # ---- 感知与控制类 ----
    "sensor_pressure": {"label": "压力变送器", "category": "sensor",  "group": "感知仪表",   "w": 164, "h": 100},
    "sensor_temp":     {"label": "温度变送器", "category": "sensor",  "group": "感知仪表",   "w": 164, "h": 100},
    "sensor_level":    {"label": "液位计",     "category": "sensor",  "group": "感知仪表",   "w": 164, "h": 100},
    "flowmeter":       {"label": "流量计",     "category": "sensor",  "group": "感知仪表",   "w": 164, "h": 100},
    "plc":             {"label": "PLC/控制柜", "category": "control", "group": "控制系统",   "w": 166, "h": 100},
    "gateway":         {"label": "通信网关",   "category": "control", "group": "控制系统",   "w": 166, "h": 100},
    "generic":         {"label": "通用设备",   "category": "process", "group": "其他设备",   "w": 160, "h": 100},
}

# 别名顺序：长别名优先，避免「冷却水泵」被短词误判
DEVICE_ALIASES = {
    "进线柜": "incoming", "高压进线柜": "incoming", "低压进线柜": "incoming", "进线": "incoming", "市电进线": "incoming", "电源进线": "incoming",
    "干式变压器": "transformer", "油浸式变压器": "transformer", "电力变压器": "transformer", "变压器": "transformer",
    "低压母线": "busbar", "母线": "busbar", "母排": "busbar",
    "动力馈线柜": "feeder", "低压馈线柜": "feeder", "高压出线柜": "feeder", "出线柜": "feeder", "馈线柜": "feeder", "开关柜": "feeder", "配电柜": "feeder", "配电箱": "feeder",
    "变频调速器": "vfd", "变频器": "vfd",
    "离心泵": "pump", "冷冻水泵": "pump", "冷却水泵": "pump", "循环水泵": "pump", "给水泵": "pump", "排水泵": "pump", "水泵": "pump", "泵": "pump",
    "清水池": "tank", "蓄水池": "tank", "储水罐": "tank", "储罐": "tank", "水箱": "tank", "水池": "tank", "气压罐": "tank",
    "分水器": "manifold", "集水器": "manifold", "汇管": "manifold", "母管": "manifold",
    "水冷离心式冷水机组": "chiller", "变频离心冷水机组": "chiller", "离心冷水机组": "chiller", "冷水机组": "chiller", "制冷机组": "chiller", "冷机": "chiller",
    "冷却塔": "cooling_tower",
    "电动调节阀": "valve", "调节阀": "valve", "电动阀": "valve", "阀门": "valve",
    "轴流风机": "fan", "冷却风机": "fan", "风机": "fan", "风扇": "fan",
    "异步电动机": "motor", "电动机": "motor", "电机": "motor",
    "压力变送器": "sensor_pressure", "压差变送器": "sensor_pressure", "压力传感器": "sensor_pressure",
    "温度变送器": "sensor_temp", "温度传感器": "sensor_temp", "热电阻": "sensor_temp", "热电偶": "sensor_temp",
    "液位变送器": "sensor_level", "液位计": "sensor_level",
    "电磁流量计": "flowmeter", "涡街流量计": "flowmeter", "流量计": "flowmeter",
    "泵站控制柜": "plc", "冷站控制柜": "plc", "可编程控制器": "plc", "控制柜": "plc", "控制单元": "plc", "plc": "plc",
    "通信网关": "gateway", "边缘网关": "gateway", "网关": "gateway",
    "柴油发电机": "generator", "发电机": "generator",
    "双电源切换装置": "ats", "双电源切换": "ats", "ats": "ats",
    "不间断电源": "ups", "ups": "ups",
    "光伏阵列": "pv", "光伏组件": "pv", "光伏": "pv",
    "光伏逆变器": "inverter", "储能变流器": "inverter", "逆变器": "inverter",
    "储能电池舱": "storage", "电池储能": "storage", "储能舱": "storage", "储能电池": "storage", "储能": "storage",
    "多功能电表": "meter", "智能电表": "meter", "电能表": "meter", "电表": "meter",
    "组合式空调机组": "load", "空调末端机组": "load", "空调末端": "load", "空调机组": "load",
    "充电桩群": "load", "充电桩": "load", "照明负载": "load", "动力负载": "load", "用电负载": "load", "负载": "load",
    "换热站": "generic", "换热器": "generic", "其他设备": "generic", "通用设备": "generic",
}

POINT_KIND_ALIASES = {
    "measure": "measure", "测量": "measure", "遥测": "measure", "模拟量": "measure", "ai": "measure", "输入": "measure",
    "counter": "measure", "累计": "measure", "累计量": "measure",
    "status": "status", "状态": "status", "遥信": "status", "开关量": "status", "di": "status", "反馈": "status",
    "control": "control", "控制": "control", "遥控": "control", "do": "control", "控制指令": "control",
    "setpoint": "setpoint", "设定": "setpoint", "设定值": "setpoint", "给定": "setpoint", "给定值": "setpoint", "sp": "setpoint",
}

CONNECTION_KIND_ALIASES = {
    "electrical": "electrical", "电气": "electrical", "电气连接": "electrical", "电力": "electrical", "电缆": "electrical", "e": "electrical",
    "process": "process", "工艺": "process", "工艺连接": "process", "管道": "process", "水路": "process", "风路": "process", "介质": "process", "p": "process",
    "signal": "signal", "通信": "signal", "信号": "signal", "通讯": "signal", "控制": "signal", "电缆信号": "signal", "s": "signal",
}

CATEGORY_LABELS = {
    "electrical": "供配电系统",
    "process": "工艺系统",
    "sensor": "仪表与感知",
    "control": "控制系统",
}

GROUP_ORDER = ["供电系统", "供配电系统", "新能源系统", "动力设备", "水系统", "冷源系统", "冷却系统", "工艺管路", "通风设备", "用电负载", "计量仪表", "感知仪表", "控制系统", "其他设备"]


def _clean(raw):
    return str(raw).strip().lower().replace(" ", "").replace("－", "-") if raw is not None else ""


def resolve_device_type(raw):
    """把自由文本设备类型归一为目录键。无法识别时返回 generic。"""
    text = _clean(raw)
    if not text:
        return "generic"
    if text in DEVICE_CATALOG:
        return text
    # 直接包含目录键（英文）
    for key in sorted(DEVICE_CATALOG, key=len, reverse=True):
        if len(key) >= 4 and key in text:
            return key
    # 中文别名：最长优先
    for alias in sorted(DEVICE_ALIASES, key=len, reverse=True):
        if alias in text:
            return DEVICE_ALIASES[alias]
    return "generic"


def resolve_point_kind(raw, tag=""):
    text = _clean(raw)
    if text in POINT_KIND_ALIASES:
        return POINT_KIND_ALIASES[text]
    for alias, kind in sorted(POINT_KIND_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias and alias in text:
            return kind
    tag_u = str(tag or "").upper()
    if tag_u in ("RUN", "START", "ONLINE", "FAULT", "ALM", "READY"):
        return "status"
    return "measure"


def resolve_connection_kind(raw, from_type="", to_type=""):
    text = _clean(raw)
    if text in CONNECTION_KIND_ALIASES:
        return CONNECTION_KIND_ALIASES[text]
    for alias, kind in sorted(CONNECTION_KIND_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias and alias in text:
            return kind
    if not text:
        ec = DEVICE_CATALOG.get(from_type, {}).get("category")
        tc = DEVICE_CATALOG.get(to_type, {}).get("category")
        if ec == "electrical" and tc == "electrical":
            return "electrical"
        if ec in ("process", "sensor") and tc in ("process", "sensor"):
            return "process"
        return "signal"
    return "process"


def catalog_brief():
    """供前端展示的能力清单。"""
    cats = {}
    for key, meta in DEVICE_CATALOG.items():
        cats.setdefault(meta["category"], []).append({"type": key, "label": meta["label"]})
    return {"total": len(DEVICE_CATALOG), "categories": cats}
