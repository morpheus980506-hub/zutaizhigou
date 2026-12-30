"""Real Edge interaction check for experiment records using an explicitly marked Mock."""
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
BASE = os.environ.get("ZC_BASE", "http://127.0.0.1:8772")


async def run(port, tmp):
    edge = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run",
                             f"--remote-debugging-port={port}", f"--user-data-dir={tmp}", BASE + "/#/experiments"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws = None
    try:
        pages = None
        for _ in range(80):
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
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
                if message.get("id") == ident:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message.get("result", {})
                observe(message)

        async def settle(seconds=.6):
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                try:
                    observe(json.loads(await asyncio.wait_for(ws.recv(), timeout=.2)))
                except asyncio.TimeoutError:
                    pass

        async def evaluate(expression):
            result = await command("Runtime.evaluate", {"expression": expression, "returnByValue": True})
            if result.get("exceptionDetails"):
                raise RuntimeError(result["exceptionDetails"])
            return result.get("result", {}).get("value")

        async def wait_for(expression, timeout=20):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if await evaluate(expression):
                    return True
                await settle(.2)
            raise RuntimeError("等待条件超时：" + expression)

        async def capture(name):
            result = await command("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
            path = OUT / name
            path.write_bytes(base64.b64decode(result["data"]))
            return {"path": str(path), "bytes": path.stat().st_size}

        await command("Runtime.enable")
        await command("Log.enable")
        await command("Page.enable")
        await command("Network.enable")
        await command("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(OUT), "eventsEnabled": True})
        await command("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1100, "deviceScaleFactor": 1, "mobile": False})
        await command("Page.reload", {"ignoreCache": True})
        await wait_for("document.querySelectorAll('#workspaceExperimentProject option').length >= 3")
        await wait_for("window.ZStudio.state.projects.length >= 3 && !!document.querySelector('#workspaceExperimentRecords')")
        await settle(1)

        initial_records = await evaluate("document.querySelectorAll('.center-record').length")
        # Client-side invalid input must not call the experiment endpoint.
        await evaluate("document.querySelector('#workspaceExperimentCost').value='-1';document.querySelector('#workspaceExperimentCost').dispatchEvent(new Event('input',{bubbles:true}));document.querySelector('#workspaceRunExperiment').click()")
        validation = await evaluate("document.querySelector('#workspaceExperimentStatus').textContent")
        await evaluate("document.querySelector('#workspaceExperimentCost').value='0.02';document.querySelector('#workspaceExperimentCost').dispatchEvent(new Event('input',{bubbles:true}));document.querySelector('#workspaceRunExperiment').click()")
        await wait_for("document.querySelectorAll('.center-record').length > " + str(initial_records) + " && !document.querySelector('#workspaceRunExperiment').disabled", 45)
        await settle(1)
        automatic = await evaluate("({message:document.querySelector('#workspaceExperimentStatus').textContent,records:document.querySelectorAll('.center-record').length,status:document.querySelector('.center-record .center-status').textContent,groups:document.querySelectorAll('#workspaceExperimentResult tbody tr').length,interface:document.querySelector('.center-record-body .center-note').textContent,snapshot:document.querySelector('[data-condition-snapshot]')?.textContent||''})")
        top_shot = await capture("experiment-run-desktop.png")
        await evaluate("document.querySelector('[data-condition-snapshot] > summary').click();document.querySelector('[data-condition-snapshot]').scrollIntoView({block:'start'})")
        await settle(.5)
        snapshot_shot = await capture("experiment-snapshot-desktop.png")
        await evaluate("document.querySelector('[data-condition-snapshot] > summary').click()")

        # Complete human-only fields; the automatic comparison is not editable.
        await evaluate("""(()=>{
          const root=document.querySelector('.center-record');
          const set=(selector,value)=>{const n=root.querySelector(selector);n.value=value;n.dispatchEvent(new Event('input',{bubbles:true}));};
          set('[data-manual-meta="tester"]','浏览器自动验证');
          set('[data-manual-meta="environment"]','本地 Mock 接口自动验收；不是真实云端模型、现场设备实测或独立盲测');
          set('[data-manual-meta="codeVersion"]','browser-verification-v1.4.0');
          set('[data-manual-meta="notes"]','仅验证自动归档、人工录入、确认、读回和导出功能');
          set('[data-manual-group="enhanced"][data-manual-field="totalBindings"]','10');
          set('[data-manual-group="enhanced"][data-manual-field="correctBindings"]','8');
          set('[data-manual-group="enhanced"][data-manual-field="injectedFaults"]','4');
          set('[data-manual-group="enhanced"][data-manual-field="detectedFaults"]','3');
          set('[data-manual-group="enhanced"][data-manual-field="manualCorrections"]','2');
          set('[data-manual-group="enhanced"][data-manual-field="reviewMinutes"]','6.5');
          root.querySelector('[data-manual-acknowledged]').click();
        })()""")
        await evaluate("document.querySelector('[data-experiment-save][data-confirm=\"true\"]').click()")
        await wait_for("document.querySelector('.center-record .center-status')?.textContent === '已确认'")
        await settle(1)
        confirmed = await evaluate("({summary:document.querySelector('.experiment-metrics').textContent,status:document.querySelector('.center-record .center-status').textContent,tester:document.querySelector('[data-manual-meta=\"tester\"]').value})")
        await evaluate("document.querySelector('.center-manual-meta').scrollIntoView({block:'start'})")
        await settle(.5)
        manual_shot = await capture("experiment-manual-desktop.png")

        # Reload to prove server persistence rather than in-memory-only display.
        await command("Page.reload", {"ignoreCache": True})
        await wait_for("document.querySelectorAll('.center-record').length >= 1")
        await evaluate("document.querySelector('.center-record > summary').click()")
        await settle(.5)
        persisted = await evaluate("({status:document.querySelector('.center-record .center-status').textContent,tester:document.querySelector('[data-manual-meta=\"tester\"]').value,correct:document.querySelector('[data-manual-group=\"enhanced\"][data-manual-field=\"correctBindings\"]').value,environment:document.querySelector('[data-manual-meta=\"environment\"]').value})")

        await evaluate("document.querySelector('#workspaceExportExperiments').click();document.querySelector('[data-experiment-download]').click()")
        await settle(1.5)
        csv_path = OUT / "实验记录汇总.csv"
        json_downloads = list(OUT.glob("exp_*-实验记录.json"))
        downloads = {"csv": csv_path.is_file() and csv_path.stat().st_size > 100,
                     "json": bool(json_downloads and json_downloads[-1].stat().st_size > 1000)}

        await command("Emulation.setDeviceMetricsOverride", {"width": 375, "height": 812, "deviceScaleFactor": 1, "mobile": True})
        await evaluate("document.querySelector('.center-record').scrollIntoView({block:'start'})")
        await settle(.7)
        mobile = await evaluate("({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,saveButtonHeight:document.querySelector('[data-experiment-save]').getBoundingClientRect().height})")
        mobile_shot = await capture("experiment-record-mobile.png")
        performance = await evaluate("({resources:performance.getEntriesByType('resource').length,transferBytes:performance.getEntriesByType('resource').reduce((n,r)=>n+(r.transferSize||0),0)})")
        result = {"validation": validation, "automatic": automatic, "confirmed": confirmed,
                  "persisted": persisted, "downloads": downloads, "mobile": mobile,
                  "performance": performance,
                  "screenshots": [top_shot, snapshot_shot, manual_shot, mobile_shot],
                  "consoleErrors": errors, "httpErrors": bad_responses,
                  "scope": "本地 Mock 功能验收，不是实际模型实验结果。"}
        if "非负有效数值" not in (validation or ""):
            errors.append("非法费用未拦截")
        if not automatic or automatic.get("groups") != 3 or automatic.get("status") != "待确认":
            errors.append("运行后未自动归档或状态错误")
        if not automatic or not all(value in automatic.get("snapshot", "") for value in ("semantic-v1", "pure-v1", "provider_default", "Mock")):
            errors.append("实验条件自动快照显示不完整")
        if not confirmed or "80%" not in confirmed.get("summary", "") or "75%" not in confirmed.get("summary", ""):
            errors.append("人工汇总未正确显示")
        if not persisted or persisted.get("correct") != "8" or persisted.get("status") != "已确认":
            errors.append("实验记录刷新后未正确读回")
        if not all(downloads.values()):
            errors.append("JSON 或 CSV 下载失败")
        elif not all(value in csv_path.read_text(encoding="utf-8-sig") for value in ("输入指纹", "实际执行模式", "提示词版本", "semantic-v1")):
            errors.append("汇总 CSV 缺少实验条件快照字段")
        if mobile and mobile.get("scrollWidth", 0) > mobile.get("width", 0):
            errors.append("窄屏存在页面横向溢出")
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
    with tempfile.TemporaryDirectory(prefix="experiment-browser-", dir=OUT) as tmp:
        result = asyncio.run(run(9225, tmp))
    (OUT / "experiment-browser.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["consoleErrors"] or result["httpErrors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
