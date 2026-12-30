"""Operator CLI: verify backups, recover to a new folder, check delivery gaps."""
from pathlib import Path
import argparse
import json
import sys
import threading
import urllib.request
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import maintenance
from app.version import VERSION


def read_backup(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(maintenance.MAX_TOTAL + 1)
    if len(raw) > maintenance.MAX_TOTAL:
        raise maintenance.BackupError("备份文件超过 128 MiB")
    return raw


def main(argv=None):
    parser = argparse.ArgumentParser(description="组态智构维护工具；恢复只写入全新目录，不覆盖现有数据")
    sub = parser.add_subparsers(dest="command", required=True)
    backup = sub.add_parser("backup", help="从运行中的本机服务获取一致性备份")
    backup.add_argument("--url", default="http://127.0.0.1:8770")
    backup.add_argument("--out", required=True, help="新 ZIP 文件路径，不覆盖已有文件")
    for name in ("verify", "restore"):
        command = sub.add_parser(name)
        command.add_argument("archive")
        if name == "restore":
            command.add_argument("--to", required=True, help="尚不存在的新目录；父目录必须已存在")
    doctor = sub.add_parser("doctor", help="只读检查本地数据和部署缺口")
    doctor.add_argument("--root", type=Path, default=ROOT)
    doctor.add_argument("--profile", choices=("local", "lan", "field"), default="local")
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            url = urllib.parse.urlsplit(args.url)
            if url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost") or url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
                raise ValueError("请使用本机服务地址，例如 http://127.0.0.1:8770")
            # A local redirect must never send the request to another host.
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *unused):
                    return None
            with urllib.request.build_opener(NoRedirect).open(args.url.rstrip("/") + "/api/maintenance/backup", timeout=60) as response:
                raw = response.read(maintenance.MAX_TOTAL + 1)
            _, result = maintenance.validate(raw)
            with Path(args.out).open("xb") as stream:
                stream.write(raw)
        elif args.command == "verify":
            _, result = maintenance.validate(read_backup(args.archive))
        elif args.command == "restore":
            result = maintenance.restore(read_backup(args.archive), args.to)
        else:
            result = maintenance.diagnose(args.root / "data/projects", args.root / "data/history", threading.RLock(), VERSION, args.profile)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result.get("automatedChecksPassed") is False else 0
    except (OSError, ValueError) as exc:
        print("操作失败：" + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
