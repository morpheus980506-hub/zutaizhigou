"""Local lab launcher: no dependency installation, no existing-data deletion."""
import argparse
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'lab/.env'


def main(argv=None):
    parser = argparse.ArgumentParser(description='虚拟设备 → MQTT → PostgreSQL 只读联调环境')
    parser.add_argument('action', choices=('init','start','status','stop','test'))
    parser.add_argument('--no-open',action='store_true')
    args = parser.parse_args(argv)
    if args.action in ('init','start') and not CONFIG.exists():
        with CONFIG.open('x',encoding='ascii') as stream:
            stream.write('ZC_LAB_DB_PASSWORD=' + secrets.token_urlsafe(32) + '\n')
        if os.name != 'nt':
            CONFIG.chmod(0o600)
    if args.action == 'init':
        print('本机虚拟联调配置已就绪；密码未打印，不要提交 lab/.env。')
        return 0
    if not shutil.which('docker'):
        print('未检测到 Docker。请安装并启动 Docker Desktop 后，再双击“启动虚拟联调.bat”。\n普通工作台和动画教程不需要 Docker；说明见 docs/VIRTUAL_LAB.md。')
        return 2
    if not CONFIG.exists():
        print('缺少本机配置，请先运行 python scripts/lab.py init。')
        return 2
    match = re.fullmatch(r'ZC_LAB_DB_PASSWORD=([A-Za-z0-9_-]{32,100})\s*', CONFIG.read_text(encoding='ascii'))
    if not match:
        print('lab/.env 格式不正确；请按运维说明修复，已有数据库不要重新生成密码。')
        return 2
    env = dict(os.environ,ZC_LAB_DB_PASSWORD=match[1])
    base = ['docker','compose','--project-directory',str(ROOT/'lab'),'-f',str(ROOT/'lab/compose.yml')]
    try:
        check = subprocess.run(['docker','info','--format','{{.ServerVersion}}'],capture_output=True,timeout=12)
        if check.returncode:
            print('Docker 引擎尚未运行，请先启动 Docker Desktop，再重试。')
            return 2
        if args.action == 'status':
            command = base + ['ps']
        elif args.action == 'stop':
            command = base + ['stop']
        elif args.action == 'test':
            command = base + ['run','--rm','test']
        else:
            command = base + ['up','--build','--wait','--wait-timeout','180','-d']
        code = subprocess.call(command, env=env)
        if code:
            print('虚拟联调未就绪。保留了原有数据；检查 Docker 输出、镜像下载和8870端口。')
            return code
        if args.action == 'start':
            print('虚拟联调台：http://127.0.0.1:8870/\n只使用虚拟设备数据；工作台原项目未迁移。')
            if not args.no_open and os.environ.get('ZC_NO_OPEN') != '1':
                webbrowser.open('http://127.0.0.1:8870/')
        return 0
    except (OSError,subprocess.TimeoutExpired):
        print('无法连接 Docker，请检查 Docker Desktop 是否正常运行。')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
