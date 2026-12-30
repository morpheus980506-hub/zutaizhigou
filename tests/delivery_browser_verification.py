"""Real Edge check: export a standard package, import it, and create a draft."""
import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request
import zipfile

import websockets

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "verification"
EDGE = os.environ.get("EDGE_PATH", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
BASE = os.environ.get("ZC_BASE", "http://127.0.0.1:8774")
PROJECT = os.environ.get("ZC_BROWSER_PROJECT", "").strip()


async def run(port, tmp):
    target = BASE + "/#/project/" + PROJECT + "/overview"
    edge = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run",
                             f"--remote-debugging-port={port}", f"--user-data-dir={tmp}", target],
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
            method, params = message.get("method", ""), message.get("params", {})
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
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
                if message.get("id") == ident:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message.get("result", {})
                observe(message)

        async def settle(seconds=.5):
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

        async def wait_for(expression, timeout=25):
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
        await command("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1050, "deviceScaleFactor": 1, "mobile": False})
        await command("Page.reload", {"ignoreCache": True})
        await wait_for("window.ZStudio?.state.current?.id === " + json.dumps(PROJECT))
        await settle(1)
        await evaluate("document.querySelector('#btnDeliverable').click()")
        package = None
        for _ in range(60):
            matches = sorted(OUT.glob(PROJECT + "-r*-标准工程成果包.zip"), key=lambda p: p.stat().st_mtime)
            if matches and matches[-1].stat().st_size > 1000:
                package = matches[-1]
                break
            await settle(.2)
        if not package:
            raise RuntimeError("浏览器未下载标准工程成果包")
        with zipfile.ZipFile(package) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            for name, digest in manifest["files"].items():
                if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                    raise RuntimeError("下载成果包摘要不一致：" + name)
            names = set(archive.namelist())
        package_check = {"name": package.name, "bytes": package.stat().st_size, "files": len(names),
                         "tables": len([n for n in names if n.startswith("tables/") and n.endswith(".csv")]),
                         "projectId": manifest["projectId"]}

        await evaluate("document.querySelector('#btnImport').click()")
        await wait_for("!!document.querySelector('#wfPackageFile')")
        document = await command("DOM.getDocument", {"depth": 1})
        node = await command("DOM.querySelector", {"nodeId": document["root"]["nodeId"], "selector": "#wfPackageFile"})
        await command("DOM.setFileInputFiles", {"nodeId": node["nodeId"], "files": [str(package)]})
        await wait_for("document.querySelector('#wfStatus')?.textContent.includes('校验通过')")
        import_status = await evaluate("document.querySelector('#wfStatus').textContent")
        import_values = await evaluate("({title:document.querySelector('#wfTitle').value,devices:JSON.parse(document.querySelector('[data-table=devices]').value).length,points:JSON.parse(document.querySelector('[data-table=points]').value).length})")
        import_shot = await capture("delivery-import-desktop.png")
        await command("Emulation.setDeviceMetricsOverride", {"width": 375, "height": 812, "deviceScaleFactor": 1, "mobile": True})
        await settle(.5)
        mobile = await evaluate("({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,previewButtonHeight:document.querySelector('#wfPreview').getBoundingClientRect().height})")
        mobile_shot = await capture("delivery-import-mobile.png")
        await command("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1050, "deviceScaleFactor": 1, "mobile": False})
        await evaluate("document.querySelector('#wfPreview').click()")
        await wait_for("window.ZStudio?.state.current?.id && window.ZStudio.state.current.id !== " + json.dumps(PROJECT) + " && !document.querySelector('#wfPackageFile')", 35)
        await settle(1)
        created = await evaluate("({id:ZStudio.state.current.id,title:ZStudio.state.current.title,review:ZStudio.state.current.review.status,publication:ZStudio.state.current.publication.status,revision:ZStudio.state.current.revision})")
        draft_shot = await capture("delivery-draft-desktop.png")
        performance = await evaluate("({resources:performance.getEntriesByType('resource').length,transferBytes:performance.getEntriesByType('resource').reduce((n,r)=>n+(r.transferSize||0),0)})")
        result = {"package": package_check, "importStatus": import_status, "importValues": import_values,
                  "createdDraft": created, "mobile": mobile, "performance": performance,
                  "screenshots": [import_shot, mobile_shot, draft_shot],
                  "consoleErrors": errors, "httpErrors": bad_responses,
                  "scope": "本地临时工程浏览器验收，不调用真实模型，不写入正式项目记录。"}
        if package_check["tables"] != 7 or package_check["projectId"] != PROJECT:
            errors.append("成果包内容或工程编号不正确")
        if not import_values or import_values["devices"] < 1 or import_values["points"] < 1:
            errors.append("成果包导入后输入表为空")
        if not created or created["review"] != "pending" or created["publication"] != "draft" or created["revision"] != 1:
            errors.append("导入后没有形成独立待复核草稿")
        if mobile and mobile.get("scrollWidth", 0) > mobile.get("width", 0):
            errors.append("窄屏导入窗口存在页面横向溢出")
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
    if not PROJECT:
        raise SystemExit("请通过 ZC_BROWSER_PROJECT 指定临时验收工程 ID")
    if not Path(EDGE).is_file():
        raise SystemExit("Edge 不存在；可通过 EDGE_PATH 指定浏览器")
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="delivery-browser-", dir=OUT) as tmp:
        result = asyncio.run(run(9226, tmp))
    (OUT / "delivery-browser.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["consoleErrors"] or result["httpErrors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
