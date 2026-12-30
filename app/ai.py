# -*- coding: utf-8 -*-
"""可选的大模型语义增强适配层（OpenAI 兼容 chat/completions）。

设计原则：大模型只负责语义层面的决策（KPI、趋势、页面命名、告警建议、解读），
对象建模、布局、绑定与规则校验由确定性编译器完成，避免模型幻觉直接进入工程配置。
未配置模型时，引擎自动退回离线知识推理，所有功能仍可运行。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from . import model_profiles

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / "ai.env"

_STATUS_DEFAULT = {"configured": False, "baseUrl": "", "model": "", "label": "离线知识引擎", "provider": "", "mode": "offline"}


def _load_env_file():
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _clean_base(url):
    url = (url or "").strip().rstrip("/")
    if url.endswith("/chat/completions"):
        return url
    if url.endswith("/v1"):
        return url + "/chat/completions"
    return url + "/v1/chat/completions"


def get_config():
    profile = model_profiles.config()
    if profile is not None:
        return profile
    return get_environment_config()


def get_environment_config():
    _load_env_file()
    base = (os.environ.get("AI_BASE_URL") or "").strip()
    model = (os.environ.get("AI_MODEL") or "").strip()
    key = (os.environ.get("AI_API_KEY") or "").strip()
    local = bool(re.search(r"(://(localhost|127\.0\.0\.1|0\.0\.0\.0)(:|/|$))", base))
    configured = bool(base and model and (key or local))
    return {"configured": configured, "base": base, "model": model, "key": key if (key or local) else ("local" if local else "")}


def status(cfg=None):
    cfg = get_config() if cfg is None else cfg
    if not cfg["configured"]:
        return dict(_STATUS_DEFAULT)
    host = re.sub(r"^https?://", "", cfg["base"]).split("/")[0]
    return {"configured": True, "baseUrl": host, "model": cfg["model"], "label": cfg.get('name') or f"AI增强 · {cfg['model']}",
            "provider": host, "mode": "openai_compatible"}


SYSTEM_PROMPT = """你是工业自动化监控组态（HMI/SCADA）设计专家，同时熟悉电力、给排水、暖通与工业数据建模。
你会收到一个工业场景的自然语言需求，以及已结构化的设备、连接、点位信息，和编译器生成的基线方案。
请在基线方案之上做语义层面的优化，只输出一个 JSON 对象，不要输出任何解释或 Markdown 代码块。

JSON 结构：
{
  "summary": "120-200字的方案解读：场景目标、监测对象、页面与告警控制要点、复用价值",
  "kpis": ["从测量类点位中选择4-6个最有全局代表性的核心指标的点位ID"],
  "trendPoints": ["从测量类点位中选择2-4个最值得做实时趋势的点位ID"],
  "pages": [{"kind": "overview|electrical|process|trend", "name": "不超过10个汉字的页面名称", "description": "不超过36字的页面职责说明"}],
  "alarms": [{"pointId": "仅限测量类点位", "high": 数字或null, "low": 数字或null, "level": "critical|warning|info", "message": "简洁的告警描述"}],
  "insights": ["3-4条场景洞察或工程注意事项，每条不超过30字"],
  "reuseNote": "一句话说明该方案可跨哪些相似场景复用（不超过60字）"
}

硬性要求：
1. 只能使用输入中真实存在的 pointId；kpis、trendPoints 不得选累计量（如 TOTAL）或状态/设定类点位。
2. pages 只能包含基线已有的 kind，不得新增或删除页面种类，只能优化名称与职责描述；overview 必填。
3. alarms 阈值必须落在点位量程内，且要符合工程常识与该场景需求；不修改未提及点位的阈值。level 仅用 critical/warning/info。不要为累计量建议上限告警。
4. 输出必须是严格合法的 JSON（UTF-8，双引号，无尾逗号），不要用代码块包裹。"""


def _extract_json(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("模型响应不包含 JSON 对象")
    obj = json.loads(text[start:end + 1])
    if not isinstance(obj, dict):
        raise ValueError("模型响应不是 JSON 对象")
    return obj


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _completion(cfg, messages, telemetry=None):
    url = _clean_base(cfg['base'])
    started = time.perf_counter()
    if telemetry is not None:
        telemetry.clear()
        telemetry.update({"model": cfg.get("model", ""), "endpoint": re.sub(r"^https?://", "", url).split("/")[0], "success": False,
                          "requestAttempts": 1, "retryCount": 0, "parameters": generation_parameters(cfg)})
    body = {'model': cfg['model'], 'messages': messages}
    for key in ('temperature', 'top_p'):
        if cfg.get(key) is not None:
            body[key] = cfg[key]
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode('utf-8'), method='POST')
    req.add_header('Content-Type', 'application/json')
    if cfg['key'] and cfg['key'] != 'local':
        req.add_header('Authorization', 'Bearer ' + cfg['key'])
    try:
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=30) as resp:
            raw = resp.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError('模型响应超过 1MB')
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'模型接口 HTTP {exc.code}，请检查地址、密钥、模型名和账户状态') from None
    except (urllib.error.URLError, socket.timeout, TimeoutError):
        raise RuntimeError('模型接口不可达或超时，请检查地址和网络') from None
    try:
        data = json.loads(raw)
        if telemetry is not None:
            telemetry.update({"latencyMs": round((time.perf_counter() - started) * 1000, 2),
                              "responseBytes": len(raw), "success": True})
            usage = data.get("usage")
            if isinstance(usage, dict):
                telemetry["usage"] = {k: v for k, v in usage.items()
                                      if k in ("prompt_tokens", "completion_tokens", "total_tokens") and type(v) in (int, float)}
        content = data['choices'][0]['message']['content']
        if isinstance(content, list):
            content = ''.join(part.get('text', '') for part in content if isinstance(part, dict))
        if not isinstance(content, str) or not content.strip():
            raise ValueError()
        return content
    except (ValueError, KeyError, IndexError, TypeError):
        raise ValueError('接口未返回有效的 Chat Completions 消息') from None


def test_profile(pid):
    cfg = model_profiles.config(pid)
    if cfg is None:
        cfg = get_environment_config()
    if not cfg.get('configured'):
        raise ValueError('请先填写接口地址、模型名和 API Key；本机服务可不填 Key')
    _completion(cfg, [{'role': 'user', 'content': 'Reply with OK only.'}])
    return {'model': cfg['model'], 'name': cfg.get('name') or cfg['model']}


def request_plan(payload, cfg=None, telemetry=None):
    """调用 OpenAI 兼容接口。成功返回 plan dict；未配置或失败抛出异常（由引擎降级）。"""
    cfg = get_config() if cfg is None else cfg
    if not cfg["configured"]:
        raise RuntimeError("未配置大模型接口")
    user = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    content = _completion(cfg, [{'role':'system','content':SYSTEM_PROMPT}, {'role':'user','content':user}], telemetry=telemetry)
    plan = _extract_json(content)
    for key in ("kpis", "trendPoints", "pages", "alarms", "insights"):
        if key in plan and not isinstance(plan[key], list):
            raise ValueError(f"模型字段 {key} 必须为数组，已拒绝不完整方案")
    for key in ("pages", "alarms"):
        if any(not isinstance(row, dict) for row in plan.get(key, [])):
            raise ValueError(f"模型字段 {key} 的条目必须为对象")
    return plan


PURE_GENERATION_PROMPT = """你是工业监控组态工程设计模型。这是对照实验中的“纯模型生成组”，不提供规则引擎基线。
根据用户给出的自然语言需求与设备、连接、点位表，直接输出一个完整 JSON 工程草稿，不要输出解释或 Markdown。
必须包含 name、industry、requirement、devices、connections、points、pages、alarms 八个字段。
devices、connections、points 必须保留输入对象的稳定标识，不得虚构点位；points 使用 deviceId 与 tag 标识。
pages 中每个页面包含 id、name、kind；场景页包含 widgets、edges，总览页包含 kpis，趋势页包含 series。
所有绑定只能引用输入中存在的设备和点位。告警阈值必须在点位量程内。此结果仅用于实验评估，不会直接发布或控制设备。"""


SEMANTIC_PROMPT_VERSION = "semantic-v1"
PURE_PROMPT_VERSION = "pure-v1"


def generation_parameters(cfg=None):
    """Parameters not sent in the request are explicitly recorded as provider defaults."""
    cfg = cfg or {}
    return {"temperature": cfg.get("temperature", "provider_default"), "topP": cfg.get("top_p", "provider_default"),
            "requestFields": ["model", "messages"] + [k for k in ('temperature', 'top_p') if cfg.get(k) is not None],
            "note": "未填写的参数使用服务商默认值；填写的参数按快照发送。"}


def prompt_metadata():
    return {
        "semantic": {"version": SEMANTIC_PROMPT_VERSION, "sha256": hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()},
        "pureModel": {"version": PURE_PROMPT_VERSION, "sha256": hashlib.sha256(PURE_GENERATION_PROMPT.encode("utf-8")).hexdigest()},
    }


def request_pure_generation(payload, cfg=None, telemetry=None):
    """Evaluation-only generation without a rule-engine baseline.

    The result is never saved as an operable project or used for control.
    """
    cfg = get_config() if cfg is None else cfg
    if not cfg["configured"]:
        raise RuntimeError("未配置大模型接口")
    user = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    content = _completion(cfg, [{"role": "system", "content": PURE_GENERATION_PROMPT},
                                {"role": "user", "content": user}], telemetry=telemetry)
    result = _extract_json(content)
    if not isinstance(result, dict):
        raise ValueError("纯模型生成结果不是 JSON 对象")
    return result
