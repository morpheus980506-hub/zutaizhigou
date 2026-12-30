"""Optional Edge CDP smoke check; does not call any external model or website."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

import websockets

ROOT = Path(__file__).resolve().parents[1]
EDGE = os.environ.get("EDGE_PATH", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
BASE = os.environ.get("ZC_BASE", "http://127.0.0.1:8770")
PROJECT = os.environ.get("ZC_BROWSER_PROJECT", "").strip()


async def run(port, tmp):
    target_url = BASE + "/#/project/" + PROJECT + "/overview"
    edge = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run",
                             f"--remote-debugging-port={port}", f"--user-data-dir={tmp}", target_url],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws = None
    try:
        pages = None
        for _ in range(60):
            try:
                candidates = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1))
                pages = [p for p in candidates if p.get("type") == "page" and not p.get("url", "").startswith("chrome-extension://")]
                if pages:
                    break
                pages = None
            except Exception:
                await asyncio.sleep(.1)
        if not pages:
            raise RuntimeError("Edge DevTools 未启动")
        ws = await asyncio.wait_for(websockets.connect(pages[0]["webSocketDebuggerUrl"], max_size=20 * 1024 * 1024), timeout=10)
        seq = 0
        errors, bad_responses = [], []
        async def command(method, params=None):
            nonlocal seq
            seq += 1; ident = seq
            await ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
            while True:
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                if message.get("id") == ident:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message.get("result", {})
                observe(message)
        def observe(message):
            method = message.get("method", ""); params = message.get("params", {})
            if method == "Runtime.exceptionThrown":
                errors.append(params.get("exceptionDetails", {}).get("text", "Runtime exception"))
            elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
                errors.append("console.error: " + " ".join(str(a.get("value", a.get("description", ""))) for a in params.get("args", [])))
            elif method == "Log.entryAdded" and params.get("entry", {}).get("level") == "error":
                errors.append(params["entry"].get("text", "Log error"))
            elif method == "Network.responseReceived" and params.get("response", {}).get("status", 200) >= 400:
                bad_responses.append({"status": params["response"]["status"], "url": params["response"]["url"]})
        await command("Runtime.enable"); await command("Log.enable"); await command("Page.enable"); await command("Network.enable")
        await command("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        navigation = {"url": target_url, "method": "browser-command-line"}
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            try:
                observe(json.loads(await asyncio.wait_for(ws.recv(), timeout=.5)))
            except asyncio.TimeoutError:
                pass
        await command("Runtime.evaluate", {"expression": "document.querySelector('#bannerReview')?.click()"})
        await command("Runtime.evaluate", {"expression": "document.querySelector('[data-wf-tab=ai]')?.click()"})
        await asyncio.sleep(.5)
        title = await command("Runtime.evaluate", {"expression": "document.title", "returnByValue": True})
        modal = await command("Runtime.evaluate", {"expression": "({url:location.href,readyState:document.readyState,title:document.querySelector('.modal.workflow h2')?.textContent,ai:document.querySelector('[data-wf-pane=ai]')?.innerText.slice(0,400),width:innerWidth,scrollWidth:document.documentElement.scrollWidth})", "returnByValue": True})
        # Pixel capture is intentionally not retried in this headless environment.
        # The separately captured ui-main.png is the visual artifact; this pass
        # verifies runtime state, console errors and HTTP responses only.
        result = {"title": title.get("result", {}).get("value"), "navigation": navigation,
                  "modal": modal.get("result", {}).get("value"), "consoleErrors": errors, "httpErrors": bad_responses}
        if not result["title"] or not result["modal"] or not result["modal"].get("ai"):
            result["consoleErrors"].append("目标工程或 AI 复核窗口未完成加载")
        return result
    finally:
        if ws:
            await ws.close()
        edge.terminate()
        try:
            edge.wait(timeout=5)
        except subprocess.TimeoutExpired:
            edge.kill(); edge.wait(timeout=5)


def main():
    if not PROJECT:
        raise SystemExit("请通过 ZC_BROWSER_PROJECT 指定仍存在的验收工程 ID")
    if not Path(EDGE).is_file():
        raise SystemExit("Edge 不存在；可通过 EDGE_PATH 指定浏览器")
    with tempfile.TemporaryDirectory(prefix="browser-check-", dir=ROOT / "docs/verification") as tmp:
        result = asyncio.run(run(9223, tmp))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["consoleErrors"] or result["httpErrors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
