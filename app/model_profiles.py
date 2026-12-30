"""Local named Chat Completions profiles. Public views never include keys."""
import json
import math
import os
import threading
import uuid
import urllib.parse
from pathlib import Path

FILE = Path(os.environ['ZC_MODEL_PROFILES_FILE']) if os.environ.get('ZC_MODEL_PROFILES_FILE') else Path(__file__).resolve().parents[1] / 'data' / 'model-profiles.json'
LOCK = threading.RLock()


def read():
    with LOCK:
        if not FILE.exists():
            return {'active': 'environment', 'profiles': []}
        data = json.loads(FILE.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('profiles'), list):
            raise ValueError('模型配置文件格式错误，请检查 data/model-profiles.json')
        return data


def write(data):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = FILE.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(FILE)


def public():
    data = read()
    return {'active': data['active'], 'profiles': [{k: v for k, v in p.items() if k != 'key'} | {'hasKey': bool(p.get('key'))} for p in data['profiles']]}


def local_url(url):
    return urllib.parse.urlsplit(url).hostname in ('localhost', '127.0.0.1', '::1')


def save(body):
    with LOCK:
        data = read()
        pid = body.get('id') or 'model_' + uuid.uuid4().hex[:12]
        old = next((p for p in data['profiles'] if p['id'] == pid), None)
        if body.get('id') and not old:
            raise ValueError('接口配置不存在，请重新打开设置')
        name, base, model = [str(body.get(k) or '').strip() for k in ('name', 'base', 'model')]
        if not name or len(name) > 60 or not model or len(model) > 160:
            raise ValueError('请填写接口名称（最多60字）和模型名（最多160字）')
        parsed = urllib.parse.urlsplit(base)
        try:
            parsed.port
        except ValueError:
            raise ValueError('接口地址端口无效')
        if len(base) > 1000 or parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('请填写完整 http(s) 地址，不包含账号、查询参数或片段')
        if any(p['id'] != pid and p['name'] == name for p in data['profiles']):
            raise ValueError('接口名称已存在，请换一个名称')
        if not old and len(data['profiles']) >= 30:
            raise ValueError('最多保存30个接口配置')
        key = str(body.get('key') or '').strip()
        if body.get('clearKey'):
            key = ''
        if not key.isascii() or any(ord(c)<32 or ord(c)==127 for c in key) or len(key) > 4096:
            raise ValueError('API Key 格式无效')
        if not key and old and not body.get('clearKey'):
            if base.rstrip('/') != old['base'].rstrip('/') and old.get('key'):
                raise ValueError('接口地址已改变，请重新填写 API Key，或勾选清除密钥')
            key = old.get('key', '')
        row = {'id': pid, 'name': name, 'base': base.rstrip('/'), 'model': model, 'key': key}
        for field, high in (('temperature', 2), ('top_p', 1)):
            value = body.get(field, old.get(field) if old else None)
            if value in (None, ''):
                continue
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= high:
                raise ValueError(field + ' 超出有效范围')
            row[field] = value
        data['profiles'] = [row if p['id'] == pid else p for p in data['profiles']] if old else data['profiles'] + [row]
        write(data)
        return pid


def activate(pid):
    with LOCK:
        data = read()
        if pid not in ('offline', 'environment') and not any(p['id'] == pid for p in data['profiles']):
            raise ValueError('接口配置不存在')
        data['active'] = pid
        write(data)


def delete(pid):
    with LOCK:
        data = read()
        if not any(p['id'] == pid for p in data['profiles']):
            raise ValueError('接口配置不存在')
        data['profiles'] = [p for p in data['profiles'] if p['id'] != pid]
        if data['active'] == pid:
            data['active'] = 'offline'
        write(data)


def config(pid=None):
    data = read()
    pid = data['active'] if pid is None else pid
    if pid == 'environment':
        return None
    row = next((p for p in data['profiles'] if p['id'] == pid), None)
    if not row:
        return {'configured': False, 'base': '', 'model': '', 'key': '', 'name': '本地规则'}
    return dict(row, configured=bool(row['key'] or local_url(row['base'])))
