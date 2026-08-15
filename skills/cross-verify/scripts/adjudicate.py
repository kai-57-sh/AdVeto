#!/usr/bin/env python3
"""cross-verify · 交叉验证与三灯分级 Skill（确定性仲裁）

融合三路证据 —— 通用词库轨（forbidden-scan）、行业规则包轨（industry-pack）、
法规 RAG 语义轨（regulation-rag 示例输出）—— 对每条宣称产出终判与三灯分级：

    AUTO_PASS / AUTO_BLOCK / GREY_REVIEW

仲裁原则（对应方案中的"单向棘轮"安全边界）：
  1. 双轨同判违规            -> BLOCK（置信度取较高轨）
  2. 任一轨违规 + 另一轨告警  -> BLOCK（机器只升级风险，不因弱信号放过）
  3. 单轨违规（另一轨未命中） -> BLOCK，但标记 single_track，进入复核抽样
  4. 词库 block × 语义 pass   -> GREY_REVIEW（互证冲突，防误杀也防漏判）
  5. 任一轨 grey             -> GREY_REVIEW（灰色一律交人）
  6. 双轨皆 pass             -> PASS（豁免命中记录在案，可回溯）

高风险白名单（医疗器械 / 收益保证 / 功效宣称 / 灰色分歧）强制 human_review=true，
由 Leader 升级法务在 Element 终审 —— "审批与回滚"由此成为场景内生需求。

用法：
  python3 adjudicate.py --claims s2.json --hits hits-s2.json \
      --rag rag-track/s2.json --pack packs/finance.json -o adjudication-s2.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

# 复用 forbidden-scan 的 AC 匹配底层（跨 Skill 目录引用，保持单一实现）
# _HERE = skills/cross-verify/scripts -> parents[1] = skills
_HERE = Path(__file__).resolve().parent
_SCAN_PATH = _HERE.parents[1] / "forbidden-scan" / "scripts" / "lexicon_scan.py"
_spec = importlib.util.spec_from_file_location("lexicon_scan", _SCAN_PATH)
lexicon_scan = importlib.util.module_from_spec(_spec)
sys.modules["lexicon_scan"] = lexicon_scan  # dataclass 解析依赖 sys.modules 注册
_spec.loader.exec_module(lexicon_scan)

ADJUDICATOR_VERSION = "0.1.0"

# 高风险行业：命中即整批进入法务终审视野
HIGH_RISK_INDUSTRIES = {"medical_device", "pharma", "medical_service", "finance", "consumer_finance", "investment"}

# 高风险类目白名单：这些类目的 BLOCK 即便双轨一致也强制人工复核
REVIEW_CATEGORIES = {
    "收益保证", "风险隐瞒", "夸大收益",
    "疗效断言", "疗效数据", "疗效证据", "功效保证", "疾病治疗功能", "药物替代暗示",
    "安全性断言", "权威背书",
}


# --------------------------------------------------------------------------- #
# 输入装配
# --------------------------------------------------------------------------- #
def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def locate_claims(text: str, claims: dict) -> list[dict]:
    """把 claims 的 quote 定位到素材文本（span 由管线统一计算，杜绝手抄偏移）。"""
    located = []
    for claim in claims["claims"]:
        start = text.find(claim["quote"])
        located.append({**claim, "span": [start, start + len(claim["quote"])] if start >= 0 else None,
                        "located": start >= 0})
    return located


def pack_overlay(text: str, pack: dict) -> list[dict]:
    """行业规则包轨：把包内规则展开为词条组做一次 AC 匹配，输出与词库轨同构的 hits。"""
    rules = {alt: rule for rule in pack["rules"] for alt in rule["pattern"].split("|")}
    hits = []
    for start, end, term in lexicon_scan.match_patterns(text, list(rules)):
        rule = rules[term]
        hits.append({
            "term": term, "category": rule["category"], "severity": rule["severity"],
            "law_ref": rule["law_ref"], "span": [start, end], "excerpt": text[start:end],
            "exempt": False, "exempt_by": None, "pack": pack["pack"],
        })
    return hits


def merge_hits(*hit_groups: list[dict]) -> list[dict]:
    """多轨命中合并，按 (起点, 词条) 去重 —— 词库与规则包重叠词条只保留一份。"""
    seen: set[tuple[int, str]] = set()
    merged = []
    for hits in hit_groups:
        for hit in hits:
            key = (hit["span"][0], hit["term"])
            if key not in seen:
                seen.add(key)
                merged.append(hit)
    return sorted(merged, key=lambda h: h["span"][0])


# --------------------------------------------------------------------------- #
# 仲裁核心
# --------------------------------------------------------------------------- #
def _overlaps(hit: dict, claim: dict) -> bool:
    if not claim["located"]:
        return False
    s1, e1 = hit["span"]
    s2, e2 = claim["span"]
    return s1 < e2 and s2 < e1


def _lex_verdict(claim: dict, hits: list[dict]) -> dict:
    """聚合落在这条宣称上的机械轨证据：block > warn > pass；豁免命中单独记录。"""
    mine = [h for h in hits if _overlaps(h, claim)]
    effective = [h for h in mine if not h["exempt"]]
    exempted = [h for h in mine if h["exempt"]]
    if any(h["severity"] == "block" for h in effective):
        level = "block"
    elif effective:
        level = "warn"
    else:
        level = "pass"
    return {"level": level, "hits": effective, "exempted": exempted,
            "terms": sorted({h["term"] for h in effective})}


def _decide(lex: dict, sem: dict | None) -> tuple[str, str]:
    """返回 (终判, 判据说明)。规则见模块 docstring 的仲裁原则 1-6。"""
    level = lex["level"]
    sem_v = sem["verdict"] if sem else "missing"

    # 语义轨未给出可引用判定 —— "无引用即降级人工"：无论机械轨证据多强都不自动定案
    if sem_v == "missing":
        if level == "block":
            return "GREY_REVIEW", "语义轨无判定（无引用即降级人工），词库 block 待人核"
        if level == "warn":
            return "GREY_REVIEW", "语义轨无判定（无引用即降级人工），弱信号待人工"
        return "PASS", "双轨无信号（机械轨未命中，语义轨无判定）"

    if sem_v == "violation":
        if level == "block":
            return "BLOCK", "双轨一致违规（词库 block × 语义 violation）"
        if level == "warn":
            return "BLOCK", "语义轨违规 + 词库告警，棘轮升级"
        return "BLOCK", "单轨语义违规（机械轨未命中），棘轮升级并进入复核抽样"
    if level == "block":
        if sem_v == "pass":
            return "GREY_REVIEW", "词库 block 与语义 pass 互证冲突，交人工裁量"
        return "GREY_REVIEW", "词库 block × 语义灰色，分歧交人工"
    if sem_v == "grey" or level == "warn":
        return "GREY_REVIEW", "存在弱信号（warn/grey），保守升级人工"
    return "PASS", "双轨一致通过" + ("（含豁免命中）" if lex["exempted"] else "")


def adjudicate(claims_doc: dict, text: str, hits: list[dict], rag: dict,
               pack: dict | None) -> dict:
    claims = locate_claims(text, claims_doc)
    judgments = {j["claim_id"]: j for j in rag["judgments"]}
    industry = claims_doc["industry"]

    verdicts, conflicts = [], []
    for claim in claims:
        lex = _lex_verdict(claim, hits)
        sem = judgments.get(claim["id"])
        final, basis = _decide(lex, sem)
        # 高风险白名单：灰色分歧必审；BLOCK 项落在高风险行业或高风险类目时必审。
        # PASS 项不进入人工队列 —— 分级自动化的意义正在于此。
        high_risk_hit = (
            industry in HIGH_RISK_INDUSTRIES
            or any(h["category"] in REVIEW_CATEGORIES for h in lex["hits"])
        )
        need_human = final == "GREY_REVIEW" or (final == "BLOCK" and high_risk_hit)
        if final == "GREY_REVIEW":
            conflicts.append({
                "claim_id": claim["id"],
                "lex_track": lex["level"],
                "sem_track": sem["verdict"] if sem else "missing",
                "resolution": "GREY_REVIEW",
                "reason": basis,
            })
        conf_pool = ([sem["confidence"]] if sem else []) + ([0.99] if lex["hits"] else []) or [0.5]
        verdicts.append({
            "claim_id": claim["id"],
            "quote": claim["quote"],
            "claim_type": claim["claim_type"],
            "span": claim["span"],
            "lex_track": {
                "level": lex["level"], "terms": lex["terms"],
                "law_refs": sorted({h["law_ref"] for h in lex["hits"]}),
                "exempted_terms": sorted({h["exempt_by"] for h in lex["exempted"]} - {None}),
            },
            "sem_track": {
                "verdict": sem["verdict"] if sem else "missing",
                "law_ref": sem["law_ref"] if sem else None,
                "confidence": sem["confidence"] if sem else None,
            },
            "final": final,
            "basis": basis,
            "confidence": round(max(conf_pool), 2),
            "human_review": need_human,
        })

    # 机械轨命中但未落入任何宣称（Parser 漏抽）—— 未覆盖 ≠ 通过，显式升级人工
    orphan_policy = []
    for hit in hits:
        if not hit["exempt"] and not any(_overlaps(hit, c) for c in claims):
            orphan_policy.append({"term": hit["term"], "span": hit["span"],
                                  "law_ref": hit["law_ref"], "resolution": "GREY_REVIEW",
                                  "reason": "机械轨命中未落入解析宣称，Parser 漏抽，强制人工"})

    if any(v["final"] == "BLOCK" for v in verdicts):
        overall = "AUTO_BLOCK"
    elif any(v["final"] == "GREY_REVIEW" for v in verdicts) or orphan_policy:
        overall = "GREY_REVIEW"
    else:
        overall = "AUTO_PASS"

    located = [c for c in claims if c["located"]]
    return {
        "adjudicator": "cross-verify",
        "adjudicator_version": ADJUDICATOR_VERSION,
        "material_id": claims_doc["material_id"],
        "industry": industry,
        "industry_pack": pack["pack"] if pack else None,
        "industry_pack_version": pack["version"] if pack else None,
        "overall": overall,
        "verdicts": verdicts,
        "conflicts": conflicts,
        "orphan_policy": orphan_policy,
        "coverage": {
            "claims_total": len(claims),
            "claims_located": len(located),
            "claims_adjudicated": len(verdicts),
            "unparsed_claims": [c["id"] for c in claims if not c["located"]],
        },
        "human_review_queue": [v["claim_id"] for v in verdicts if v["human_review"]],
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="交叉验证与三灯分级（确定性仲裁）")
    ap.add_argument("--claims", required=True, help="Parser 宣称清单 JSON")
    ap.add_argument("--material", required=True, help="素材原文（用于 quote 定位与规则包扫描）")
    ap.add_argument("--hits", required=True, help="forbidden-scan 输出 JSON")
    ap.add_argument("--rag", required=True, help="regulation-rag 语义轨 JSON")
    ap.add_argument("--pack", help="行业规则包 JSON（可选）")
    ap.add_argument("-o", "--out", help="仲裁结果 JSON 输出路径（缺省打印到 stdout）")
    args = ap.parse_args()

    claims_doc = load_json(Path(args.claims))
    text = Path(args.material).read_text(encoding="utf-8")
    hits_doc = load_json(Path(args.hits))
    rag = load_json(Path(args.rag))
    pack = load_json(Path(args.pack)) if args.pack else None

    pack_hits = pack_overlay(text, pack) if pack else []
    merged = merge_hits(hits_doc["hits"], pack_hits)
    result = adjudicate(claims_doc, text, merged, rag, pack)

    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
        print(f"[cross-verify] {result['material_id']} -> {result['overall']} "
              f"(人工复核 {len(result['human_review_queue'])} 项) -> {args.out}")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
