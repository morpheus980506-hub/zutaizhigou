"""Bounded project backups, isolated recovery and non-mutating deployment checks.

Only projects and configuration history are in scope. Credentials and application
code are deliberately outside the archive format. Hashes detect corruption; they
do not authenticate the archive's author.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import zipfile
import zlib
from datetime import datetime

from . import assurance

FORMAT = "zutaizhigou-workspace"
SCHEMA_VERSION = 1
MAX_FILES = 5000
MAX_FILE = 4 * 1024 * 1024
MAX_TOTAL = 128 * 1024 * 1024
PID = r"pjt_[a-f0-9]{10}"
MEMBER = re.compile(r"(?:projects/(" + PID + r")\.json|history/(" + PID + r")/r([0-9]{6})\.json)")


class BackupError(ValueError):
    pass


def _has_link(path):
    # Windows short (8.3) paths may resolve to a different spelling without
    # being a link. Inspect reparse attributes instead of comparing strings.
    for node in (path, *path.parents):
        if node.is_symlink():
            return True
        if node.exists() and getattr(node.lstat(), "st_file_attributes", 0) & 0x400:
            return True
    return False


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non-finite JSON")))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise BackupError("备份数据不是有效 JSON") from exc


def _project(raw, name):
    match = MEMBER.fullmatch(name)
    if not match:
        raise BackupError("备份包含不允许的路径")
    p = _json(raw)
    pid = match[1] or match[2]
    if not isinstance(p, dict) or p.get("id") != pid:
        raise BackupError("工程编号与备份路径不一致：" + name)
    if not isinstance(p.get("title"), str) or not p["title"] or not all(isinstance(p.get(k), list) and p[k] for k in ("devices", "points", "pages")):
        raise BackupError("工程缺少名称、设备、点位或页面：" + name)
    revision = p.get("revision", 1)
    if type(revision) is not int or not 1 <= revision <= 999999:
        raise BackupError("工程版本号无效：" + name)
    if match[3] and revision != int(match[3]):
        raise BackupError("历史版本号与文件名不一致：" + name)
    try:
        if not assurance.audit(p)["ok"]:
            raise BackupError("工程结构检查未通过：" + name)
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        raise BackupError("工程结构无效：" + name) from exc
    return p


def _summary(files, manifest):
    return {"format": FORMAT, "schemaVersion": SCHEMA_VERSION,
            "createdAt": manifest["createdAt"], "appVersion": manifest["appVersion"],
            "projects": sum(n.startswith("projects/") for n in files),
            "history": sum(n.startswith("history/") for n in files),
            "files": len(files), "bytes": sum(map(len, files.values())),
            "scope": "项目、配置历史及保存的模拟运行值；不含模型密钥、程序、临时草稿、浏览器趋势或告警记录"}


def create(projects_dir, history_dir, lock, app_version):
    files = {}
    with lock:
        for prefix, folder in (("projects", Path(projects_dir)), ("history", Path(history_dir))):
            if not folder.exists():
                continue
            if not folder.is_dir():
                raise BackupError("数据目录路径实际为文件")
            if _has_link(folder):
                raise BackupError("数据目录不能经过链接")
            paths = folder.glob("*.json") if prefix == "projects" else folder.glob("*/*.json")
            total = sum(map(len, files.values()))
            for path in sorted(paths):
                name = prefix + "/" + path.relative_to(folder).as_posix()
                if _has_link(path) or path.stat().st_size > MAX_FILE:
                    raise BackupError("数据文件为链接或超过 4 MiB：" + name)
                raw = path.read_bytes()
                if len(raw) > MAX_FILE:
                    raise BackupError("数据文件超过 4 MiB：" + name)
                _project(raw, name)
                total += len(raw)
                if len(files) >= MAX_FILES or total > MAX_TOTAL:
                    raise BackupError("备份超过上限（5000 个文件／128 MiB），请分库归档")
                files[name] = raw
        manifest = {"format": FORMAT, "schemaVersion": SCHEMA_VERSION,
                    "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "appVersion": app_version,
                    "files": {n: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()} for n, raw in files.items()}}
        # Same validator is used before download and before any recovery writes.
        _relationships(files)
    buf = io.BytesIO()
    manifest_raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    if len(manifest_raw) > MAX_FILE or len(manifest_raw) + sum(map(len, files.values())) > MAX_TOTAL:
        raise BackupError("包含清单的备份超过大小上限")
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", manifest_raw)
        for name, raw in files.items():
            z.writestr(name, raw)
    return buf.getvalue(), _summary(files, manifest)


def _relationships(files):
    for name, raw in files.items():
        match = MEMBER.fullmatch(name)
        if match and match[2]:
            current = files.get("projects/" + match[2] + ".json")
            if current is None:
                raise BackupError("历史版本缺少对应工程：" + name)
            if _json(raw).get("revision", 1) > _json(current).get("revision", 1):
                raise BackupError("历史版本高于当前工程：" + name)


def validate(raw):
    if len(raw) > MAX_TOTAL:
        raise BackupError("备份文件超过 128 MiB")
    files = {}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            members = z.infolist()
            names = [i.filename for i in members]
            if len(members) > MAX_FILES + 1 or len(set(names)) != len(names):
                raise BackupError("备份文件数量超限或路径重复")
            if "manifest.json" not in names:
                raise BackupError("缺少备份清单；请使用维护与备份生成的 ZIP")
            total = 0
            for info in members:
                mode = info.external_attr >> 16
                if (info.filename != "manifest.json" and not MEMBER.fullmatch(info.filename)) or info.is_dir() or stat.S_ISLNK(mode) or info.flag_bits & 1:
                    raise BackupError("备份包含不允许的路径、链接或加密文件")
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise BackupError("仅支持 Stored 或 Deflate 压缩的备份")
                total += info.file_size
                if info.file_size > MAX_FILE or total > MAX_TOTAL:
                    raise BackupError("备份解压大小超限")
            manifest = _json(z.read("manifest.json"))
            if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or type(manifest.get("schemaVersion")) is not int or manifest["schemaVersion"] != SCHEMA_VERSION:
                raise BackupError("不支持的备份格式版本")
            if not all(isinstance(manifest.get(k), str) and 0 < len(manifest[k]) <= 100 for k in ("createdAt", "appVersion")):
                raise BackupError("备份来源信息无效")
            entries = manifest.get("files")
            if not isinstance(entries, dict) or set(entries) != set(names) - {"manifest.json"}:
                raise BackupError("清单与文件集合不一致")
            for name, entry in entries.items():
                data = z.read(name)
                if not isinstance(entry, dict) or type(entry.get("bytes")) is not int or entry["bytes"] != len(data) or entry.get("sha256") != hashlib.sha256(data).hexdigest():
                    raise BackupError("备份内容校验失败：" + name)
                _project(data, name)
                files[name] = data
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError, zlib.error) as exc:
        raise BackupError("ZIP 损坏或使用了不支持的压缩方式") from exc
    _relationships(files)
    return files, _summary(files, manifest)


def restore(raw, destination):
    """Recover to a new directory only; never replace an existing workspace."""
    files, summary = validate(raw)
    target = Path(destination).absolute()
    if target.exists() or target.is_symlink():
        raise BackupError("恢复目标已存在；请选择一个全新的目录")
    if _has_link(target.parent):
        raise BackupError("恢复目录不能经过链接")
    parent = target.parent.resolve(strict=True)
    target = parent / target.name
    stage = Path(tempfile.mkdtemp(prefix=".zc-recover-", dir=parent))
    try:
        for name, data in files.items():
            path = stage / "data" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        for folder in ("projects", "history"):
            (stage / "data" / folder).mkdir(parents=True, exist_ok=True)
        (stage / "RECOVERY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        # On POSIX rename can replace an empty directory: reserve target with mkdir
        # then move only into that reserved directory, rolling it back on failure.
        target.mkdir()
        try:
            os.rename(stage / "data", target / "data")
            os.rename(stage / "RECOVERY.json", target / "RECOVERY.json")
        except BaseException:
            shutil.rmtree(target)
            raise
    finally:
        shutil.rmtree(stage)
    return summary


def diagnose(projects_dir, history_dir, lock, app_version, profile="local"):
    if profile not in ("local", "lan", "field"):
        raise ValueError("部署类型应为 local、lan 或 field")
    checks = []
    def add(code, status, detail):
        checks.append({"code": code, "status": status, "detail": detail})
    try:
        if not Path(projects_dir).is_dir():
            raise BackupError("项目目录不存在，请核对程序目录或先初始化工作区")
        _, info = create(projects_dir, history_dir, lock, app_version)
        add("project_store", "pass", f"{info['projects']} 个工程、{info['history']} 份历史可读，结构检查通过")
    except (OSError, ValueError) as exc:
        info = None
        add("project_store", "fail", str(exc))
    try:
        folder = Path(projects_dir)
        while not folder.exists():
            folder = folder.parent
        free = shutil.disk_usage(folder).free
        add("disk_capacity", "pass" if free >= 512 * 1024 * 1024 else "warning", "剩余空间充足" if free >= 512 * 1024 * 1024 else "剩余空间低于建议值 512 MiB，请清理或迁移")
    except OSError:
        add("disk_capacity", "warning", "无法读取磁盘剩余空间")
    add("backup_recovery", "manual", "支持校验与隔离恢复；须在本次交付环境完成一次恢复演练并保存记录")
    if profile in ("lan", "field"):
        add("identity_permissions", "blocked", "尚无认证账号、角色权限、会话撤销和可信操作审计，不能交付多人写入服务")
        add("network_deployment", "blocked", "尚未验收 TLS、代理、服务管理和负载容量")
    if profile == "field":
        add("device_drivers", "blocked", "尚未实现现场协议驱动、点表地址与质量码；当前数据均为仿真")
        add("control_lifecycle", "blocked", "尚未实现现场写入授权、设备回读确认、超时与断线禁止控制")
        add("site_acceptance", "manual", "需完成 FAT／SAT、断电断网、恢复与现场连续运行测试")
    return {"version": app_version, "profile": profile, "checks": checks, "inventory": info,
            "automatedChecksPassed": not any(c["status"] in ("fail", "blocked") for c in checks),
            "acceptance": "未作生产验收；自动检查不能代替合同验收或第三方认证"}
