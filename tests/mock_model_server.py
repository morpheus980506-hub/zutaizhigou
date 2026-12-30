"""Local-only browser validation model. Never calls an external service."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MockModel(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        system = body["messages"][0]["content"]
        payload = json.loads(body["messages"][1]["content"])
        if "纯模型生成组" in system:
            points = payload.get("points") or []
            first = points[0] if points else {"deviceId": "D1", "tag": "P", "name": "压力", "min": 0, "max": 10}
            result = {"name": payload.get("name") or "纯模型对照", "industry": payload.get("industry") or "测试",
                      "requirement": payload.get("requirement") or "监测点位",
                      "devices": payload.get("devices", []), "connections": payload.get("connections", []), "points": points,
                      "pages": [{"id": "overview", "name": "纯模型总览", "kind": "overview",
                                 "kpis": [first["deviceId"] + "." + first["tag"].upper()] if points else []}],
                      "alarms": []}
        else:
            result = {"summary": "本地模拟模型生成的工程摘要，用于验证逐项人工复核与三组对照界面。",
                      "pages": [{"kind": "overview", "name": "AI复核总览", "description": "人工确认核心指标与全站状态。"}],
                      "insights": ["本地模拟建议，不代表现场工程结论"]}
        raw = json.dumps({"choices": [{"message": {"content": json.dumps(result, ensure_ascii=False)}}],
                          "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}}, ensure_ascii=False).encode("utf-8")
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8799)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), MockModel)
    try:
        server.serve_forever()
    finally:
        server.server_close()
