"""Optional local Edge check for the two workspace centers; no external requests or model calls."""
import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

import websockets

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "verification"
EDGE = os.environ.get("EDGE_PATH", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
BASE = os.environ.get("ZC_BASE", "http://127.0.0.1:8771")


async def run(port, tmp):
    edge = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run",
                             f"--remote-debugging-port={port}", f"--user-data-dir={tmp}", BASE + "/#/review"],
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
            except Exception:
                await asyncio.sleep(.1)
        if not pages:
            raise RuntimeError("Edge DevTools 未启动")
        ws = await asyncio.wait_for(websockets.connect(pages[0]["webSocketDebuggerUrl"], max_size=20 * 1024 * 1024), timeout=10)
        seq = 0
        errors, bad_responses = [], []

        def observe(message):
            method = message.get("method", "")
            params = message.get("params", {})
            if method == "Runtime.exceptionThrown":
                errors.append(params.get("exceptionDetails", {}).get("text", "Runtime exception"))
            elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
                errors.append("console.error")
            elif method == "Log.entryAdded" and params.get("entry", {}).get("level") == "error":
                errors.append(params["entry"].get("text", "Log error"))
            elif method == "Network.responseReceived" and params.get("response", {}).get("status", 200) >= 400:
                bad_responses.append({"status": params["response"]["status"], "url": params["response"]["url"]})

        async def command(method, params=None):
            nonlocal seq
            seq += 1
            ident = seq
            await ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
            while True:
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                if message.get("id") == ident:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message.get("result", {})
                observe(message)

        async def settle(seconds=.7):
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                try:
                    observe(json.loads(await asyncio.wait_for(ws.recv(), timeout=.2)))
                except asyncio.TimeoutError:
                    pass

        async def evaluate(expression):
            result = await command("Runtime.evaluate", {"expression": expression, "returnByValue": True})
            return result.get("result", {}).get("value")

        async def capture(name):
            result = await command("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
            path = OUT / name
            path.write_bytes(base64.b64decode(result["data"]))
            return {"path": str(path), "bytes": path.stat().st_size}

        await command("Runtime.enable")
        await command("Log.enable")
        await command("Page.enable")
        await command("Network.enable")
        await command("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        await command("Page.reload", {"ignoreCache": True})
        await settle(1.5)
        review = await evaluate("({title:document.querySelector('#workspaceTitle')?.textContent,metrics:document.querySelectorAll('.center-metric').length,rows:document.querySelectorAll('.center-review-table tbody tr').length,width:innerWidth,scrollWidth:document.documentElement.scrollWidth})")
        review_shot = await capture("workspace-review-desktop.png")
        await evaluate("document.querySelector('#navExperiments').click()")
        await settle()
        experiment = await evaluate("({title:document.querySelector('#workspaceTitle')?.textContent,projects:document.querySelectorAll('#workspaceExperimentProject option').length,runButton:document.querySelector('#workspaceRunExperiment')?.textContent,width:innerWidth,scrollWidth:document.documentElement.scrollWidth})")
        experiment_shot = await capture("workspace-experiment-desktop.png")
        await command("Emulation.setDeviceMetricsOverride", {"width": 375, "height": 812, "deviceScaleFactor": 1, "mobile": True})
        await settle()
        mobile = await evaluate("({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,formColumns:getComputedStyle(document.querySelector('.center-form-grid')).gridTemplateColumns,buttonHeight:document.querySelector('#workspaceRunExperiment').getBoundingClientRect().height})")
        mobile_shot = await capture("workspace-experiment-mobile.png")
        result = {"review": review, "experiment": experiment, "mobile": mobile,
                  "screenshots": [review_shot, experiment_shot, mobile_shot],
                  "consoleErrors": errors, "httpErrors": bad_responses}
        if not review or review.get("title") != "复核中心" or review.get("metrics") != 4 or not review.get("rows"):
            result["consoleErrors"].append("复核中心未完整渲染")
        if not experiment or experiment.get("title") != "对照实验" or not experiment.get("projects"):
            result["consoleErrors"].append("对照实验未完整渲染")
        for view in (review, experiment, mobile):
            if view and view.get("scrollWidth", 0) > view.get("width", 0):
                result["consoleErrors"].append("页面存在横向溢出")
        return result
    finally:
        if ws:
            await ws.close()
        edge.terminate()
        try:
            edge.wait(timeout=5)
        except subprocess.TimeoutExpired:
            edge.kill()
            edge.wait(timeout=5)


def main():
    if not Path(EDGE).is_file():
        raise SystemExit("Edge 不存在；可通过 EDGE_PATH 指定浏览器")
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="workspace-browser-", dir=OUT) as tmp:
        result = asyncio.run(run(9224, tmp))
    (OUT / "workspace-browser.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["consoleErrors"] or result["httpErrors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
