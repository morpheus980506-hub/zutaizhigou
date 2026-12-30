"""One-command local regression. Uses a disposable store and local mock model."""
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(AI_BASE_URL="", AI_MODEL="", AI_API_KEY="")
import server
from app import workflow, model_profiles


def main():
    folder = ROOT / "docs/verification"
    folder.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    results = []
    with tempfile.TemporaryDirectory(prefix="zutaizhigou-verify-") as tmp:
        model_profiles.FILE = Path(tmp) / 'model-profiles.json'
        env['ZC_MODEL_PROFILES_FILE'] = str(model_profiles.FILE)
        server.EXPERIMENTS_FILE = Path(tmp) / 'experiment-records.json'
        env['ZC_EXPERIMENTS_FILE'] = str(server.EXPERIMENTS_FILE)
        server.PROJECTS_DIR = Path(tmp) / "data/projects"
        server.PROJECTS_DIR.mkdir(parents=True)
        server.FLOW = workflow.Workflow(Path(tmp), server.load_project, server.save_project, server._PROJECT_LOCK)
        httpd = server.Server(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        env["ZC_BASE"] = "http://127.0.0.1:" + str(httpd.server_address[1])
        tasks = [
            ("smoke", ["tests/smoke_test.py"]),
            ("ai_mock", ["tests/ai_mock_test.py"]),
            ("engineering", ["-m", "unittest", "discover", "-s", "tests", "-p", "test_engineering.py", "-v"]),
            ("experiments", ["-m", "unittest", "discover", "-s", "tests", "-p", "test_experiments.py", "-v"]),
            ("deliverables", ["-m", "unittest", "discover", "-s", "tests", "-p", "test_deliverables.py", "-v"]),
            ("integration_regressions", ["-m", "unittest", "discover", "-s", "tests", "-p", "test_integration_regressions.py", "-v"]),
            ("model_profiles", ["-m", "unittest", "discover", "-s", "tests", "-p", "test_model_profiles.py", "-v"]),
            ("maintenance", ["-m", "unittest", "discover", "-s", "tests", "-p", "test_maintenance.py", "-v"]),
            ("virtual_lab_contract", ["-m", "unittest", "discover", "-s", "tests", "-p", "test_virtual_lab.py", "-v"]),
            ("benchmark", ["scripts/evaluate.py"]),
        ]
        if sys.platform == "win32":
            tasks.append(("windows_launchers", ["tests/windows_launcher_test.py"]))
        try:
            for name, args in tasks:
                try:
                    r = subprocess.run([sys.executable] + args, cwd=ROOT, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=60)
                    output, code = r.stdout + r.stderr, r.returncode
                except subprocess.TimeoutExpired:
                    output, code = "Test process timed out after 60 seconds", 124
                (folder / (name + ".log")).write_text(output, encoding="utf-8")
                results.append({"name": name, "exitCode": code, "passed": code == 0, "command": ["python"] + args})
                print(f"{name}: {'PASS' if code == 0 else 'FAIL'}")
                if code:
                    print(output[-3000:])
        finally:
            httpd.shutdown()
            httpd.server_close()
    report = {"at": datetime.now().astimezone().isoformat(timespec="seconds"), "python": platform.python_version(), "system": platform.platform(), "version": server.VERSION,
              "scope": "本机自动化回归、HTTP 临时存储、AI Mock 与合成案例；未调用真实模型，未访问现场设备。", "passed": all(r["passed"] for r in results), "results": results}
    (folder / "regression.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
