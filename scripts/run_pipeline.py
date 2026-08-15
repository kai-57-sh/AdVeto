#!/usr/bin/env python3
"""AdVeto 审查管线编排器 —— make demo / make demo-online 的运行入口

对一个批次（batch）执行完整审查闭环：

    素材上传(materials) → 宣称定位(claims quote 定位)
      → forbidden-scan 词库轨（AC 自动机 + 豁免，确定性）
      → industry-pack 行业轨叠加（确定性）
      → regulation-rag 语义轨（默认用批次样例保持确定性；--online 在线推理）
      → cross-verify 三灯分级仲裁（确定性）
      → evidence-pack 条款级证据包 + 批次 manifest（SHA256 锚定）

两种运行模式：
  默认（sample）：同一输入 + 同一词库 → 永远同一输出（benchmark 与审计基准）
  --online      ：语义轨经 OpenAI 兼容 API 在线推理（.env 配置 LLM_*），
                  在线判定与降级记录随产物落盘 out-online/

用法：
  python3 scripts/run_pipeline.py [--batch data/samples/batch-0801] [--run-id ...] [--online]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_VERSION = "0.1.0"

# 行业 → 规则包映射（插件契约：换行业 = 换包，管线零改动）
INDUSTRY_PACKS = {
    "food_health": "food",
    "food": "food",
    "health_supplement": "food",
    "finance": "finance",
    "consumer_finance": "finance",
    "investment": "finance",
    "medical_device": "pharma",
    "pharma": "pharma",
    "medical_service": "pharma",
}


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclass 解析依赖 sys.modules 注册
    spec.loader.exec_module(mod)
    return mod


lexicon_scan = _load_module("lexicon_scan", "skills/forbidden-scan/scripts/lexicon_scan.py")
adjudicate_mod = _load_module("adjudicate", "skills/cross-verify/scripts/adjudicate.py")
evidence_mod = _load_module("build_evidence", "skills/evidence-pack/scripts/build_evidence.py")
rag_judge = _load_module("rag_judge", "skills/regulation-rag/scripts/rag_judge.py")


def sha256_of(path: Path) -> str:
    import hashlib

    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def process_material(batch: Path, out: Path, claims_doc: dict, lexicon, book, run_id: str,
                     rag: dict) -> dict:
    mid = claims_doc["material_id"]
    material_path = batch / claims_doc["material_file"]
    text = material_path.read_text(encoding="utf-8")

    # 1) 词库轨（含豁免） + 朴素基线（关闭豁免，量化防误杀收益）
    hits = lexicon.scan(text, apply_exemptions=True)
    naive_hits = lexicon.scan(text, apply_exemptions=False)
    hits_doc = {
        "scanner": "forbidden-scan",
        "scanner_version": "0.1.0",
        "material_id": mid,
        "lexicon_version": lexicon.version,
        "lexicon_sha256": lexicon.sha256,
        "summary": lexicon.summarize(hits),
        "naive_baseline_summary": lexicon.summarize(naive_hits),
        "hits": hits,
    }
    hits_path = out / f"hits-{mid.lower()}.json"
    hits_path.write_text(json.dumps(hits_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2) 行业轨叠加 + 三灯仲裁
    pack = None
    pack_name = INDUSTRY_PACKS.get(claims_doc["industry"])
    if pack_name:
        pack = json.loads((ROOT / "skills" / "industry-pack" / "packs" / f"{pack_name}.json").read_text(encoding="utf-8"))
        pack_hits = adjudicate_mod.pack_overlay(text, pack)
        merged = adjudicate_mod.merge_hits(hits, pack_hits)
    else:
        merged = adjudicate_mod.merge_hits(hits)
    adjudication = adjudicate_mod.adjudicate(claims_doc, text, merged, rag, pack)
    adjudication_path = out / f"adjudication-{mid.lower()}.json"
    adjudication_path.write_text(json.dumps(adjudication, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3) 条款级证据包
    evidence_path = out / f"evidence-{mid}.md"
    evidence_path.write_text(
        evidence_mod.render(adjudication, claims_doc, material_path, book, run_id), encoding="utf-8")

    return {
        "material_id": mid,
        "industry": claims_doc["industry"],
        "industry_pack": pack["pack"] if pack else None,
        "overall": adjudication["overall"],
        "claims": adjudication["coverage"]["claims_total"],
        "blocks": sum(1 for v in adjudication["verdicts"] if v["final"] == "BLOCK"),
        "greys": len(adjudication["conflicts"]),
        "human_queue": len(adjudication["human_review_queue"]),
        "lexicon_fp_eliminated": hits_doc["naive_baseline_summary"]["effective"] - hits_doc["summary"]["effective"],
        "artifacts": {
            f"hits-{mid.lower()}.json": sha256_of(hits_path),
            f"adjudication-{mid.lower()}.json": sha256_of(adjudication_path),
            f"evidence-{mid}.md": sha256_of(evidence_path),
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="AdVeto 审查管线（确定性核心 + 可选在线语义轨）")
    ap.add_argument("--batch", default="data/samples/batch-0801", help="批次目录")
    ap.add_argument("--run-id", default=None, help="批次运行标识（进证据包与 manifest）")
    ap.add_argument("--lexicon", default="data/lexicons/seed-lexicon.csv")
    ap.add_argument("--regulations", default="data/regulations/advertising-law.json")
    ap.add_argument("--online", action="store_true",
                    help="语义轨改为在线推理（需 .env 配置 LLM_*）；产物写入 out-online/")
    args = ap.parse_args()
    run_id = args.run_id or ("online-20260815" if args.online else "demo-20260814")

    batch = (ROOT / args.batch).resolve()
    out = batch / ("out-online" if args.online else "out")
    out.mkdir(parents=True, exist_ok=True)

    lexicon = lexicon_scan.Lexicon(ROOT / args.lexicon, version="seed-0.1.0")
    book = evidence_mod.RegulationBook(json.loads((ROOT / args.regulations).read_text(encoding="utf-8")))
    llm_config = rag_judge.load_config() if args.online else None

    results = []
    for claims_path in sorted((batch / "claims").glob("*.json")):
        claims_doc = json.loads(claims_path.read_text(encoding="utf-8"))
        mid = claims_doc["material_id"].lower()
        if args.online:  # 语义轨在线生成并作为运行证据落盘
            rag = rag_judge.judge(claims_doc, book, llm_config)
            (out / f"rag-track-{mid}.json").write_text(
                json.dumps(rag, ensure_ascii=False, indent=2), encoding="utf-8")
        else:  # 确定性模式：使用批次内样例语义轨（同一输入永远同一输出）
            rag = json.loads((batch / "rag-track" / f"{mid}.json").read_text(encoding="utf-8"))
        results.append(process_material(batch, out, claims_doc, lexicon, book, run_id, rag))

    manifest = {
        "run_id": run_id,
        "mode": "online" if args.online else "sample",
        "llm": {"model": llm_config["model"], "base_url": llm_config["base"]} if llm_config else None,
        "pipeline": "adveto-pipeline",
        "pipeline_version": PIPELINE_VERSION,
        "batch": str(batch.relative_to(ROOT)),
        "lexicon": {"version": lexicon.version, "sha256": lexicon.sha256},
        "regulations": {"file": args.regulations, "sha256": sha256_of(ROOT / args.regulations)},
        "materials": results,
        "batch_summary": {
            "total": len(results),
            "auto_block": sum(1 for r in results if r["overall"] == "AUTO_BLOCK"),
            "grey_review": sum(1 for r in results if r["overall"] == "GREY_REVIEW"),
            "auto_pass": sum(1 for r in results if r["overall"] == "AUTO_PASS"),
            "lexicon_false_positive_eliminated": sum(r["lexicon_fp_eliminated"] for r in results),
        },
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    mode_note = f" · 语义轨在线推理（{llm_config['model']}）" if args.online else " · 语义轨样例（确定性）"
    print(f"\nAdVeto 管线完成 · run_id={run_id}{mode_note} · 产物目录 {out.relative_to(ROOT)}\n")
    print(f"{'素材':<6}{'行业':<16}{'规则包':<10}{'结论':<14}{'宣称':<5}{'BLOCK':<7}{'灰色':<5}{'人工队列':<8}")
    for r in results:
        print(f"{r['material_id']:<6}{r['industry']:<16}{r['industry_pack'] or '-':<10}"
              f"{r['overall']:<14}{r['claims']:<5}{r['blocks']:<7}{r['greys']:<5}{r['human_queue']:<8}")
    fp = manifest["batch_summary"]["lexicon_false_positive_eliminated"]
    print(f"\n防误杀：豁免机制在本批消除词库误报 {fp} 条（朴素词库基线 -> 双轨管线）")


if __name__ == "__main__":
    main()
