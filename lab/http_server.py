"""Demo-data-only read API. It cannot modify workbench projects or devices."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import urllib.parse
from . import storage

WEB = Path(__file__).resolve().parents[1] / 'web'
FILES = {'/': ('lab.html', 'text/html; charset=utf-8'), '/assets/lab.css': ('assets/lab.css','text/css; charset=utf-8'), '/assets/lab.js': ('assets/lab.js','application/javascript; charset=utf-8')}


class Handler(BaseHTTPRequestHandler):
    def send(self, status, data, kind='application/json; charset=utf-8'):
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        for k,v in {'Content-Type':kind, 'Content-Length':str(len(raw)), 'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff', 'Content-Security-Policy':"default-src 'self'; frame-ancestors 'none'; base-uri 'none'"}.items():
            self.send_header(k,v)
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        try:
            host = urllib.parse.urlsplit('//' + self.headers.get('Host',''))
            if host.hostname not in ('127.0.0.1','localhost','dashboard') or host.username or host.password:
                self.send(403, {'ok':False,'error':'只接受本机虚拟联调请求'})
                return
            path = urllib.parse.urlsplit(self.path).path
            if path == '/api/health':
                with storage.connect() as conn:
                    conn.execute('SELECT 1')
                self.send(200,dict(ok=True,lab=True,source='virtual-device',database='PostgreSQL',readOnly=True))
            elif path == '/api/telemetry':
                self.send(200,storage.snapshot())
            elif path in FILES:
                name,kind = FILES[path]
                self.send(200,(WEB/name).read_bytes(),kind)
            else:
                self.send(404,dict(ok=False,error='页面不存在'))
        except Exception:
            self.send(503,dict(ok=False,error='虚拟联调数据暂不可用，请检查 PostgreSQL 和采集服务'))

    def do_POST(self):
        self.close_connection = True
        self.send(405,dict(ok=False,error='虚拟联调台只读，不接收控制命令'))

    do_PUT = do_POST
    do_DELETE = do_POST


def main():
    storage.migrate()
    ThreadingHTTPServer(('0.0.0.0',8870),Handler).serve_forever()


if __name__ == '__main__':
    main()
