#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用当前离线引擎生成三个演示工程，写入 data/projects。

用法（在项目根目录）：
    python scripts/reset_demo.py

默认保留所有已有工程；--replace-demo 仅替换带 demo=true 标记的演示工程。
不会修改 data/samples 输入样例；新生成的项目使用不同 ID。
"""
import json
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import engine  # noqa: E402

ORDER = ["pump_station", "cold_station", "building_distribution"]


def main():
    parser = argparse.ArgumentParser(description="生成三个演示工程；默认保留所有已有工程")
    parser.add_argument("--replace-demo", action="store_true", help="只替换带 demo=true 标记的演示工程，保留用户工程")
    args = parser.parse_args()
    sample_dir = ROOT / "data" / "samples"
    project_dir = ROOT / "data" / "projects"
    project_dir.mkdir(parents=True, exist_ok=True)
    if args.replace_demo:
        for old in project_dir.glob("pjt_*.json"):
            try:
                previous = json.loads(old.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if previous.get("demo") is True and re.fullmatch(r"pjt_[a-f0-9]{10}", old.stem) and previous.get("id") == old.stem:
                old.unlink()
                history = ROOT / "data/history" / old.stem
                for snap in history.glob("r*.json"):
                    snap.unlink()
                if history.is_dir() and not any(history.iterdir()):
                    history.rmdir()
    for sid in ORDER:
        sample = json.loads((sample_dir / f"{sid}.json").read_text(encoding="utf-8"))
        project = engine.generate(dict(sample, mode="offline"), mode="offline")
        project["demo"] = True
        (project_dir / f"{project['id']}.json").write_text(
            json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        m = project["validation"]["metrics"]
        scenes = []
        for pg in project["pages"]:
            if pg["kind"] == "scene":
                scenes.append(f"{pg['id']} {pg['width']}x{pg['height']}")
        print(
            f"{project['id']}  {project['title']}  score={project['validation']['score']}  "
            f"devices={m['deviceCount']} points={m['pointCount']} conns={m['connectionCount']} "
            f"pages={m['pageCount']}  scenes=[{', '.join(scenes)}]"
        )


if __name__ == "__main__":
    main()
