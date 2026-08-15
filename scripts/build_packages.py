#!/usr/bin/env python3
"""构建各 Worker 的 AgentTeams 自定义技能包（packages/*.zip）

AgentTeams 约定：自定义 Skill 经 spec.package（ZIP 含 skills/ 目录）由 Manager 分发，
与内置 Skill 无冲突合并。ZIP 内结构遵循官方包规范：

    {worker}.zip
    ├── manifest.json      # 包元数据（官方格式）
    └── skills/<skill>/    # SKILL.md（+ scripts/ 可执行脚本、packs/ 规则数据）

用法：
  python3 scripts/build_packages.py          # 产出 packages/*.zip
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "packages"

# Worker → 随包技能映射（含跨 Skill 依赖：cross-verify/rewrite-guard 复用 forbidden-scan 底层）
WORKER_SKILLS: dict[str, list[str]] = {
    "parser": ["claim-extract"],
    "general-compliance": ["forbidden-scan", "regulation-rag"],
    "industry-specialist": ["industry-pack"],
    "cross-validator": ["cross-verify", "forbidden-scan"],
    "rewriter": ["rewrite-guard", "forbidden-scan"],
    "curator": ["evidence-pack"],
    # compliance-leader 使用框架 Team Leader 模板自带技能，无需自定义包
}


def build_worker_zip(worker: str, skills: list[str]) -> Path:
    manifest = {
        "version": "0.1.0",
        "source": {"created_for": "goai-agent-infra", "project": "adveto"},
        "worker": {
            "suggested_name": worker,
            "model": "qwen3.5-plus",
            "runtime": "qwenpaw",
            "pip_packages": [],
        },
        "skills": skills,
    }
    zip_path = OUT_DIR / f"{worker}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for skill in skills:
            skill_dir = ROOT / "skills" / skill
            for path in sorted(skill_dir.rglob("*")):
                if path.is_file():
                    zf.write(path, path.relative_to(skill_dir.parent))
    return zip_path


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    for worker, skills in WORKER_SKILLS.items():
        zip_path = build_worker_zip(worker, skills)
        with zipfile.ZipFile(zip_path) as zf:
            count = sum(1 for n in zf.namelist() if n.endswith("SKILL.md"))
        print(f"[packages] {zip_path.name:<32} {zip_path.stat().st_size:>6} B  skills={count}")


if __name__ == "__main__":
    main()
