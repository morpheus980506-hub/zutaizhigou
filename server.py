# -*- coding: utf-8 -*-
"""组态智构 · 本地 B/S 服务（仅依赖 Python 标准库）

启动：  python server.py --open
默认：  http://127.0.0.1:8784

本服务同时提供：
  · /                     组态智构创作台（Studio）
  · /embed/<projectId>    只读组态页面，可被任意第三方 Web 应用以 iframe 嵌入
  · /portal-demo/<id>     第三方业务门户嵌入示例
  · /api/*                生成、工程库、运行时数据接口
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import html
import os
import re
import shutil
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STORAGE_ROOT = Path(os.environ.get("ZC_STORAGE_ROOT", str(ROOT)))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from app import ai, engine, assurance, workflow, maintenance, governance, evaluation, experiments, deliverables  # noqa: E402
from app.version import VERSION  # noqa: E402

WEB_DIR = ROOT / "web"
SAMPLES_DIR = ROOT / "data" / "samples"
PROJECTS_DIR = Path(os.environ.get("ZC_PROJECTS_DIR", str(ROOT / "data" / "projects")))
EXPERIMENTS_FILE = Path(os.environ.get("ZC_EXPERIMENTS_FILE", str(ROOT / "data" / "experiment-records.json")))
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
SAMPLE_ORDER = ["pump_station", "cold_station", "building_distribution"]
PID_RE = r"pjt_[a-f0-9]{10}"
_SAMPLE_ID_RE = re.compile(r"^[a-z0-9_]{1,40}$")
_PROJECT_LOCK = threading.RLock()


# ----------------------------------------------------------------------------
# Data layer
# ----------------------------------------------------------------------------
def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _atomic_write(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def list_samples():
    order = list(SAMPLE_ORDER)
    files = sorted([p for p in SAMPLES_DIR.glob("*.json")])
    files.sort(key=lambda p: (order.index(p.stem) if p.stem in order else len(order), p.stem))
    out = []
    for f in files:
        try:
            payload = _read_json(f)
            n = engine.normalize_inputs(payload)
            out.append({
                "id": payload.get("id", f.stem),
                "name": payload.get("name", f.stem),
                "shortName": payload.get("shortName", payload.get("name", f.stem)),
                "industry": payload.get("industry", ""),
                "tagline": payload.get("tagline", ""),
                "summary": payload.get("summary", ""),
                "requirement": payload.get("requirement", ""),
                "counts": {"devices": len(n["devices"]), "connections": len(n["connections"]), "points": len(n["points"])},
                "pointKinds": {
                    "measure": sum(1 for p in n["points"] if p["kind"] == "measure"),
                    "status": sum(1 for p in n["points"] if p["kind"] == "status"),
                    "control": sum(1 for p in n["points"] if p["kind"] == "control"),
                    "setpoint": sum(1 for p in n["points"] if p["kind"] == "setpoint"),
                },
            })
        except Exception as exc:  # bad sample must not break the listing
            print(f"[warn] sample {f.name} skipped: {exc}")
    return out


def get_sample(sample_id: str):
    if not _SAMPLE_ID_RE.match(sample_id or ""):
        raise KeyError("样例不存在")
    path = SAMPLES_DIR / f"{sample_id}.json"
    if not path.is_file():
        raise KeyError("样例不存在")
    return _read_json(path)


def _project_path(pid: str) -> Path:
    if not re.fullmatch(PID_RE, pid or ""):
        raise KeyError("工程不存在")
    return PROJECTS_DIR / f"{pid}.json"


def load_project(pid: str):
    path = _project_path(pid)
    with _PROJECT_LOCK:
        if not path.is_file():
            raise KeyError("工程不存在或已删除")
        return governance.ensure(_read_json(path))


def save_project(project) -> None:
    path = _project_path(project["id"])
    with _PROJECT_LOCK:
        governance.ensure(project)
        project["updatedAt"] = datetime.now().astimezone().isoformat(timespec="seconds")
        _atomic_write(path, project)


def project_meta(p):
    v = p.get("validation", {})
    return {
        "id": p["id"], "title": p.get("title", ""), "industry": p.get("industry", ""),
        "createdAt": p.get("createdAt"), "updatedAt": p.get("updatedAt"),
        "summary": p.get("summary", ""),
        "score": v.get("score", 0), "checksPassed": sum(1 for c in v.get("checks", []) if c.get("status") == "pass"),
        "checksTotal": len(v.get("checks", [])),
        "engine": p.get("engine", {}),
        "pages": [{"id": pg["id"], "name": pg["name"], "kind": pg["kind"], "icon": pg.get("icon", "page")} for pg in p.get("pages", [])],
        "counts": {"devices": len(p.get("devices", [])), "points": len(p.get("points", [])), "connections": len(p.get("connections", []))},
        "alarms": len(p.get("alarms", [])),
        "revision": p.get("revision", 1), "review": p.get("review", {"status": "pending"}),
        "publication": p.get("publication", {"status": "draft"}),
        "aiPending": governance.pending_count(p),
        "audit": {k: v for k, v in p.get("audit", {}).items() if k in ("errors", "warnings", "ok")},
    }


def list_projects():
    items = []
    for f in PROJECTS_DIR.glob("pjt_*.json"):
        try:
            items.append(project_meta(_read_json(f)))
        except Exception as exc:
            print(f"[warn] project {f.name} skipped: {exc}")
    items.sort(key=lambda x: (x.get("createdAt") or "", x["id"]), reverse=True)
    return items


def delete_project(pid: str):
    path = _project_path(pid)
    with _PROJECT_LOCK:
        if not path.is_file():
            raise KeyError("工程不存在或已删除")
        path.unlink()
        folder = FLOW.history_path(pid)
        for snapshot in folder.glob("r*.json"):
            snapshot.unlink()
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
        FLOW.drafts = {k: v for k, v in FLOW.drafts.items() if v["pid"] != pid}


def _check_runtime_revision(project, revision):
    if type(revision) is not int or revision != project.get('revision', 1):
        raise workflow.Conflict('项目配置已变化或缺少版本号，请重新打开项目后操作')


def update_live(pid: str, values, base_revision=None):
    """Validate the entire command before persisting; never silently alter inputs."""
    if not isinstance(values, dict) or not values:
        raise ValueError("values 必须是非空对象")
    with _PROJECT_LOCK:
        p = load_project(pid)
        _check_runtime_revision(p, base_revision)
        pts = {x["id"]: x for x in p.get("points", [])}
        live = p.get("liveValues") or {x["id"]: x.get("init", 0) for x in p.get("points", [])}
        changed = []
        for key, raw in values.items():
            pt = pts.get(key)
            if not pt:
                raise ValueError('点位不存在：' + key)
            if not pt.get('writable'):
                raise ValueError('点位为只读：' + key)
            if raw is None or isinstance(raw, bool):
                raise ValueError('运行点位值必须是数值：' + key)
            try:
                v = float(raw)
            except (TypeError, ValueError, OverflowError):
                raise ValueError('运行点位值无效：' + key)
            if not math.isfinite(v):
                raise ValueError("运行点位值必须是有限数值")
            if pt["kind"] == "status" or pt["tag"] == "RUN":
                if v not in (0.0, 1.0):
                    raise ValueError('状态点仅接受 0 或 1：' + key)
            else:
                lo, hi = pt.get("min"), pt.get("max")
                if (lo is not None and v < float(lo)) or (hi is not None and v > float(hi)):
                    raise ValueError('数值超出点位量程：' + key)
            if abs(float(live.get(key, 0)) - v) > 1e-9:
                changed.append(key)
            live[key] = v
        if changed:
            p["liveValues"] = live
            save_project(p)
        return {"liveValues": live, "changed": changed}


def reset_live(pid: str, base_revision=None):
    with _PROJECT_LOCK:
        p = load_project(pid)
        _check_runtime_revision(p, base_revision)
        p["liveValues"] = {x["id"]: x.get("init", 0) for x in p.get("points", [])}
        save_project(p)
        return {"liveValues": p["liveValues"], "changed": [k for k in p["liveValues"]]}


FLOW = workflow.Workflow(STORAGE_ROOT, load_project, save_project, _PROJECT_LOCK)


# ----------------------------------------------------------------------------
# HTTP helpers
# ----------------------------------------------------------------------------
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
        ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8"}


class Handler(BaseHTTPRequestHandler):
    server_version = "Zutaizhigou/" + VERSION
    protocol_version = "HTTP/1.1"

    def parse_request(self):
        if not super().parse_request():
            return False
        if self.server.server_address[0] in ('127.0.0.1', '::1'):
            try:
                host = urllib.parse.urlsplit('//'+self.headers.get('Host', ''))
                valid = host.hostname in ('localhost', '127.0.0.1', '::1') and not host.username and not host.password and not host.path and not host.query and not host.fragment
            except ValueError:
                valid = False
            if not valid:
                self.close_connection = True
                self.fail(403, '本机服务仅接受本机 Host 地址')
                return False
        return True

    # -- low-level writers ---------------------------------------------------
    def _send(self, status, body: bytes, ctype="application/json; charset=utf-8", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def json(self, data, status=200, headers=None):
        self._send(status, json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"), "application/json; charset=utf-8", headers)

    def fail(self, status, message, **extra):
        self.json({"ok": False, "error": message, **extra}, status)

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ValueError("无效的 Content-Length")
        if length < 0 or length > 4 * 1024 * 1024:
            self.close_connection = True
            raise ValueError("请求体过大（上限 4MB）")
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8-sig"), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("JSON 不允许 NaN 或 Infinity")))
        except Exception as exc:
            raise ValueError(f"请求体不是合法 JSON：{exc}")

    def _safe_host(self):
        host = (self.headers.get("Host") or "127.0.0.1:8784").strip()
        if not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{3,80}", host):
            host = "127.0.0.1:8784"
        return host

    # -- static --------------------------------------------------------------
    def _serve_static(self, relpath: str):
        rel = urllib.parse.unquote(relpath)
        candidate = (WEB_DIR / rel.lstrip("/")).resolve()
        try:
            candidate.relative_to(WEB_DIR.resolve())
        except ValueError:
            self.fail(404, "页面不存在")
            return
        if not candidate.is_file():
            self.fail(404, "页面不存在")
            return
        suffix = candidate.suffix.lower()
        ctype = MIME.get(suffix, "application/octet-stream")
        headers = {"Cache-Control": "no-store" if suffix == ".html" else "no-cache"}
        self._send(200, candidate.read_bytes(), ctype, headers)

    def _serve_page(self, name: str, embed=False):
        path = WEB_DIR / name
        if not path.is_file():
            self.fail(500, f"缺少前端文件 {name}")
            return
        headers = {"Cache-Control": "no-store"}
        if embed:
            # Read-only generated pages are explicitly designed to live inside third-party portals.
            headers["Content-Security-Policy"] = "frame-ancestors *"
        else:
            headers['Content-Security-Policy'] = "frame-ancestors 'self'"
        self._send(200, path.read_bytes(), "text/html; charset=utf-8", headers)

    # -- GET -----------------------------------------------------------------
    def do_GET(self):
        try:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path == "/api/health":
                self.json({"ok": True, "name": "组态智构", "version": VERSION, "time": datetime.now().astimezone().isoformat(timespec="seconds"),
                           "ai": ai.status(), "python": sys.version.split()[0]})
                return
            if path == "/api/models":
                from app import model_profiles
                self.json(dict(ok=True, **model_profiles.public()))
                return
            if path == "/api/lab/status":
                ready = False
                try:
                    class NoLabRedirect(urllib.request.HTTPRedirectHandler):
                        def redirect_request(self, *args):
                            return None
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoLabRedirect)
                    with opener.open('http://127.0.0.1:8870/api/health', timeout=1) as response:
                        data = json.loads(response.read(8192))
                    ready = data.get('ok') is True and data.get('lab') is True and data.get('source') == 'virtual-device' and data.get('database') == 'PostgreSQL'
                except (OSError, ValueError, AttributeError):
                    pass
                docker = bool(shutil.which('docker'))
                message = '虚拟联调环境已就绪，可打开只读联调台。' if ready else '未检测到 Docker；请先安装并启动 Docker Desktop，再运行“启动虚拟联调.bat”。普通工作台和教程不受影响。' if not docker else '虚拟联调尚未就绪，请启动 Docker Desktop，再双击“启动虚拟联调.bat”。'
                self.json(dict(ok=True, dashboardReady=ready, dockerCliAvailable=docker, message=message), headers={'Cache-Control':'no-store'})
                return
            if path == "/api/maintenance":
                profile = urllib.parse.parse_qs(parsed.query).get("profile", ["local"])[0]
                try:
                    report = maintenance.diagnose(PROJECTS_DIR, FLOW.root / "data/history", _PROJECT_LOCK, VERSION, profile)
                    self.json({"ok": True, "report": report}, headers={"Cache-Control": "no-store"})
                except ValueError as exc:
                    self.fail(400, str(exc))
                return
            if path == "/api/maintenance/backup":
                try:
                    raw, _ = maintenance.create(PROJECTS_DIR, FLOW.root / "data/history", _PROJECT_LOCK, VERSION)
                    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                    self._send(200, raw, "application/zip", {"Content-Disposition": f'attachment; filename="zutaizhigou-backup-{stamp}.zip"', "Cache-Control": "no-store"})
                except maintenance.BackupError as exc:
                    self.fail(422, str(exc))
                except OSError:
                    self.fail(503, "数据文件读取失败，备份未生成；请检查文件权限和磁盘")
                return
            if path == "/api/samples":
                self.json({"ok": True, "samples": list_samples()})
                return
            m = re.fullmatch(r"/api/samples/([a-zA-Z0-9_]+)", path)
            if m:
                try:
                    self.json({"ok": True, "sample": get_sample(m.group(1))})
                except KeyError as exc:
                    self.fail(404, str(exc))
                return
            if path == "/api/ai/status":
                self.json({"ok": True, "ai": ai.status()})
                return
            if path == "/api/projects":
                self.json({"ok": True, "projects": list_projects()})
                return
            if path == "/api/experiments":
                self.json({"ok": True, **experiments.listing(EXPERIMENTS_FILE)})
                return
            if path == "/api/experiments/export.csv":
                self._send(200, experiments.export_csv(EXPERIMENTS_FILE), "text/csv; charset=utf-8",
                           {"Content-Disposition": 'attachment; filename="experiment-records.csv"', "Cache-Control": "no-store"})
                return
            m = re.fullmatch(r"/api/projects/(" + PID_RE + r")/(history|evidence|package|audit)", path)
            if m:
                try:
                    pid, action = m.groups()
                    if action == "history":
                        self.json({"ok": True, "history": FLOW.history(pid)})
                    elif action == "audit":
                        self.json({"ok": True, "audit": assurance.audit(load_project(pid))})
                    elif action == "package":
                        archive = deliverables.export_package(load_project(pid), VERSION)
                        self._send(200, archive, "application/zip", {"Content-Disposition": f'attachment; filename="{pid}-engineering-package.zip"', "Cache-Control": "no-store"})
                    else:
                        self._send(200, FLOW.evidence(pid), "application/zip", {"Content-Disposition": f'attachment; filename="{pid}-evidence.zip"', "Cache-Control": "no-store"})
                except KeyError as exc:
                    self.fail(404, str(exc))
                return
            m = re.fullmatch(r"/api/projects/(" + PID_RE + r")", path)
            if m:
                try:
                    self.json({"ok": True, "project": load_project(m.group(1))})
                except KeyError as exc:
                    self.fail(404, str(exc))
                return
            m = re.fullmatch(r"/api/projects/(" + PID_RE + r")/live", path)
            if m:
                try:
                    p = load_project(m.group(1))
                    self.json({"ok": True, "liveValues": p.get("liveValues", {}), "updatedAt": p.get("updatedAt")})
                except KeyError as exc:
                    self.fail(404, str(exc))
                return
            m = re.fullmatch(r"/api/projects/(" + PID_RE + r")/embed", path)
            if m:
                try:
                    p = load_project(m.group(1))
                except KeyError as exc:
                    self.fail(404, str(exc))
                    return
                if not governance.publishable(p):
                    self.fail(403, "当前配置尚未完成人工复核与发布，请先在“复核与版本”中处理")
                    return
                host = self._safe_host()
                base = f"http://{host}"
                pages = [{"id": pg["id"], "name": pg["name"], "kind": pg["kind"],
                          "url": f"{base}/embed/{p['id']}?page={pg['id']}&theme=dark"} for pg in p["pages"]]
                first = pages[0] if pages else None
                snippet = (f'<iframe src="{first["url"]}" title="{html.escape(p["title"], quote=True)}" width="100%" height="760" '
                           f'style="border:0;border-radius:16px" loading="lazy" allowfullscreen></iframe>') if first else ""
                self.json({"ok": True, "projectId": p["id"], "title": p["title"], "origin": base,
                           "readOnly": True, "pages": pages, "snippet": snippet,
                           "portalDemo": f"{base}/portal-demo/{p['id']}",
                           "notes": ["嵌入页面为只读运行态视图，支持实时模拟数据与设备状态动画。",
                                     "服务端已设置 Content-Security-Policy: frame-ancestors *，允许第三方门户通过 iframe 嵌入。",
                                     "当前仅支持本机页面嵌入；远程分享须在账号权限与网络部署验收后开放。"]})
                return

            if path in ("/", "/index.html"):
                self._serve_page("index.html")
                return
            m = re.fullmatch(r"/preview/(" + PID_RE + r")/?", path)
            if m:
                try:
                    load_project(m.group(1))
                except KeyError as exc:
                    self.fail(404, str(exc))
                    return
                # Internal full-screen preview remains available for drafts;
                # it is not the public/embed integration endpoint.
                self._serve_page("embed.html", embed=False)
                return
            m = re.fullmatch(r"/embed/(" + PID_RE + r")/?", path)
            if m:
                try:
                    project = load_project(m.group(1))
                except KeyError as exc:
                    self.fail(404, str(exc))
                    return
                if not governance.publishable(project):
                    self.fail(403, "工程尚未复核发布，独立嵌入访问已关闭")
                    return
                self._serve_page("embed.html", embed=True)
                return
            m = re.fullmatch(r"/portal-demo/(" + PID_RE + r")/?", path)
            if m:
                try:
                    project = load_project(m.group(1))
                except KeyError as exc:
                    self.fail(404, str(exc))
                    return
                if not governance.publishable(project):
                    self.fail(403, "工程尚未复核发布，第三方门户示例已关闭")
                    return
                self._serve_page("portal.html", embed=True)
                return
            if path == "/favicon.ico":
                self._send(204, b"", "image/x-icon")
                return
            if path.startswith("/assets/"):
                self._serve_static(path[1:])
                return
            self.fail(404, "接口或页面不存在")
        except Exception as exc:
            traceback.print_exc()
            self.fail(500, f"服务内部错误：{exc}")

    def do_HEAD(self):
        self.do_GET()

    # -- POST ----------------------------------------------------------------
    def do_POST(self):
        try:
            path = urllib.parse.urlparse(self.path).path
            origin = self.headers.get('Origin')
            if origin and origin not in ('http://' + self.headers.get('Host',''), 'https://' + self.headers.get('Host','')):
                self.close_connection = True
                self.fail(403, '不接受其他网站发起的修改请求，请在本机程序页面操作')
                return
            # 关键：无论命中哪个接口都先把请求体读完，避免 keep-alive 连接里残留
            # 未读的 JSON 字节被 HTTP/1.1 当作下一次请求的起始行。
            try:
                body = self._read_body()
            except ValueError as exc:
                self.fail(400, str(exc))
                return
            if not isinstance(body, dict):
                self.fail(400, "请求体必须是 JSON 对象")
                return
            if path in ('/api/models/save', '/api/models/activate', '/api/models/delete', '/api/models/test'):
                from app import model_profiles
                try:
                    action = path.rsplit('/', 1)[1]
                    if action == 'save':
                        pid = model_profiles.save(body)
                        self.json({'ok': True, 'id': pid})
                    elif action == 'activate':
                        model_profiles.activate(body.get('id'))
                        self.json({'ok': True, 'ai': ai.status()})
                    elif action == 'delete':
                        model_profiles.delete(body.get('id'))
                        self.json({'ok': True})
                    else:
                        self.json({'ok': True, 'result': ai.test_profile(body.get('id'))})
                except (ValueError, RuntimeError) as exc:
                    self.fail(422, str(exc))
                return
            m = re.fullmatch(r"/api/experiments/(exp_[a-f0-9]{12})/verification", path)
            if m:
                try:
                    record = experiments.update(m.group(1), body, EXPERIMENTS_FILE)
                    self.json({"ok": True, "record": record})
                except KeyError as exc:
                    self.fail(404, str(exc))
                except (ValueError, TypeError) as exc:
                    self.fail(422, str(exc))
                return
            if path == "/api/preflight":
                self.json({"ok": True, "check": assurance.preflight(body)})
                return
            if path == "/api/import/csv":
                try:
                    rows = assurance.import_csv(body.get("table"), body.get("csv"))
                    self.json({"ok": True, "rows": rows})
                except (ValueError, __import__("csv").Error) as exc:
                    self.fail(422, str(exc))
                return
            if path == "/api/import/package":
                try:
                    self.json({"ok": True, **deliverables.import_package(body.get("archiveBase64"))})
                except (ValueError, TypeError, KeyError) as exc:
                    self.fail(422, str(exc))
                return
            m = re.fullmatch(r"/api/projects/(" + PID_RE + r")/(preview|commit|review|ai-decisions|compare)", path)
            if m:
                try:
                    pid, action = m.groups()
                    if action == "preview":
                        if body.get("mode", "offline") not in ("offline", "auto"):
                            raise ValueError("mode 仅支持 offline 或 auto")
                        result = FLOW.preview(pid, body)
                        self.json({"ok": True, **result})
                    elif action == "commit":
                        self.json({"ok": True, "project": FLOW.commit(pid, body)})
                    elif action == "review":
                        self.json({"ok": True, "project": FLOW.confirm(pid, body)})
                    elif action == "ai-decisions":
                        self.json({"ok": True, "project": FLOW.resolve_ai(pid, body)})
                    else:
                        p = load_project(pid)
                        comparison = evaluation.compare_three(workflow.raw_input(p), body.get("costPer1kTokens"))
                        record = experiments.create(p, comparison, comparison["interface"], VERSION, EXPERIMENTS_FILE)
                        self.json({"ok": True, "comparison": comparison, "record": record})
                except workflow.Conflict as exc:
                    self.fail(409, str(exc))
                except engine.InputError as exc:
                    self.fail(422, "输入校验未通过", details=exc.messages)
                except (ValueError, TypeError) as exc:
                    self.fail(422, str(exc))
                except KeyError as exc:
                    self.fail(404, str(exc))
                return
            if path == "/api/generate":
                if not isinstance(body, dict):
                    self.fail(400, "请求体必须是 JSON 对象")
                    return
                mode = body.get("mode", "auto")
                if mode not in ("auto", "offline"):
                    self.fail(400, 'mode 仅支持 offline 或 auto')
                    return
                try:
                    project = engine.generate(body, mode=mode)
                    if project.get("engine", {}).get("mode") == "ai":
                        baseline = engine.generate(body, mode="offline")
                        governance.prepare_ai(project, baseline)
                    else:
                        governance.ensure(project)
                    if "overrides" in body:
                        assurance.apply_overrides(project, body["overrides"])
                        project["overrides"] = copy.deepcopy(body["overrides"])
                        project["validation"] = engine.validate_project(project)
                        project["audit"] = assurance.audit(project)
                        project["configurationFingerprint"] = assurance.fingerprint(assurance.configuration(project))
                    if not project["audit"]["ok"]:
                        self.fail(422, "独立结构检查未通过", details=[i["message"] for i in project["audit"]["issues"] if i["level"] == "error"])
                        return
                except engine.InputError as exc:
                    self.fail(422, "输入校验未通过", details=exc.messages)
                    return
                except (ValueError, TypeError, KeyError) as exc:
                    self.fail(422, "人工修正无效：" + str(exc))
                    return
                governance.mark_draft(project)
                save_project(project)
                FLOW.snapshot(project)
                result = dict(project)
                result["embedPath"] = f"/embed/{project['id']}"
                self.json({"ok": True, "project": result}, 201)
                return

            m = re.fullmatch(r"/api/projects/(" + PID_RE + r")/runtime", path)
            if m:
                try:
                    if not isinstance(body, dict):
                        raise ValueError("请求体必须是 JSON 对象")
                    res = update_live(m.group(1), body.get("values", {}), body.get('baseRevision'))
                    self.json({"ok": True, **res})
                except KeyError as exc:
                    self.fail(404, str(exc))
                except workflow.Conflict as exc:
                    self.fail(409, str(exc))
                except ValueError as exc:
                    self.fail(400, str(exc))
                return

            m = re.fullmatch(r"/api/projects/(" + PID_RE + r")/reset", path)
            if m:
                try:
                    res = reset_live(m.group(1), body.get('baseRevision'))
                    self.json({"ok": True, **res})
                except KeyError as exc:
                    self.fail(404, str(exc))
                except workflow.Conflict as exc:
                    self.fail(409, str(exc))
                return

            self.fail(404, "接口不存在")
        except Exception as exc:
            traceback.print_exc()
            self.fail(500, f"服务内部错误：{exc}")

    # -- DELETE --------------------------------------------------------------
    def do_DELETE(self):
        try:
            origin = self.headers.get('Origin')
            if origin and origin not in ('http://' + self.headers.get('Host',''), 'https://' + self.headers.get('Host','')):
                self.close_connection = True
                self.fail(403, '不接受其他网站发起的修改请求')
                return
            path = urllib.parse.urlparse(self.path).path
            m = re.fullmatch(r"/api/projects/(" + PID_RE + r")", path)
            if m:
                try:
                    delete_project(m.group(1))
                    self.json({"ok": True})
                except KeyError as exc:
                    self.fail(404, str(exc))
                return
            self.fail(404, "接口不存在")
        except Exception as exc:
            traceback.print_exc()
            self.fail(500, f"服务内部错误：{exc}")

    def log_message(self, fmt, *args):
        short = time.strftime("%H:%M:%S")
        sys.stdout.write(f"[{short}] {self.address_string()} {fmt % args}\n")
        sys.stdout.flush()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv=None):
    parser = argparse.ArgumentParser(description="组态智构 · 本地 B/S 服务")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"), help="监听地址，默认本机 127.0.0.1")
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8784"), help="监听端口，默认 8784")
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = parser.parse_args(argv)
    if args.host not in ("127.0.0.1", "localhost"):
        parser.error("当前版本尚无账号与权限，仅允许本机监听。局域网和现场部署须先完成对应验收项。")
    if not 1 <= args.port <= 65535:
        parser.error("端口必须在 1—65535 之间")
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}"
    try:
        httpd = Server((args.host, args.port), Handler)
    except OSError as exc:
        print(f"[错误] 无法监听 {args.host}:{args.port} —— {exc}\n请更换端口：python server.py --port 8780")
        return 2
    stat = ai.status()
    bar = "=" * 58
    print(bar)
    print("  组态智构 · AI 辅助工业监控组态工程生成系统  v" + VERSION)
    print("  " + bar[2:-2])
    print(f"  创作台       {url}/")
    print(f"  接口健康检查 {url}/api/health")
    print(f"  AI 语义增强  {'已配置 · ' + stat['model'] if stat['configured'] else '未配置（自动使用离线知识引擎，配置 ai.env 后启用）'}")
    print(f"  样例与工程  {ROOT / 'data'}")
    print("  按 Ctrl+C 停止服务")
    print(bar)
    sys.stdout.flush()
    if args.open:
        threading.Timer(0.9, lambda: webbrowser.open(url + "/")).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
