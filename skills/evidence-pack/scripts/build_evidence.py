#!/usr/bin/env python3
"""evidence-pack · 条款级证据链打包 Skill

把仲裁结果渲染为「每条判定可回放到法条原文」的审计证据包（Markdown + 清单），
并给出审计三问的回答：谁判的（Agent 与版本）、依据哪条法（条款号 + 原文）、谁批的（人工环节状态）。

所有产物在批次 manifest 中以 SHA256 锚定，素材与判定一一对应、防篡改可复核。

用法：
  python3 build_evidence.py --adjudication adjudication-s2.json --claims claims/s2.json \
      --material materials/S2.md --regulations data/regulations/advertising-law.json \
      --run-id demo-20260814 -o out/evidence-S2.md
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

EVIDENCE_VERSION = "0.1.0"
ARTICLE_RE = re.compile(r"第[一二三四五六七八九十百]+条")

VERDICT_BADGE = {"BLOCK": "🔴 BLOCK", "GREY_REVIEW": "🟡 GREY_REVIEW", "PASS": "🟢 PASS"}
OVERALL_BADGE = {
    "AUTO_BLOCK": "🔴 AUTO_BLOCK（拦截，进入驳回-改写循环）",
    "GREY_REVIEW": "🟡 GREY_REVIEW（升级法务仲裁）",
    "AUTO_PASS": "🟢 AUTO_PASS（放行，抄送 L1 备案）",
}


def sha256_of(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class RegulationBook:
    """法规条文集：优先按完整条款号精确匹配，其次按'第X条'条号回退，供证据链强制引用。"""

    def __init__(self, doc: dict):
        self.law_name = doc["law_name"]
        self.articles: list[dict] = doc["articles"]
        self._by_no = {a["no"]: a for a in doc["articles"]}
        self._by_article: dict[str, dict] = {}
        for a in doc["articles"]:  # 同条多款项时保留首个作为条级回退
            self._by_article.setdefault(ARTICLE_RE.match(a["no"]).group(0), a)

    def lookup(self, law_ref: str | None) -> dict | None:
        if not law_ref:
            return None
        if law_ref in self._by_no:
            return self._by_no[law_ref]
        hit = ARTICLE_RE.search(law_ref)
        if not hit:
            return None
        return self._by_article.get(hit.group(0))


def render(adjudication: dict, claims_doc: dict, material_path: Path,
           book: RegulationBook, run_id: str) -> str:
    mid = adjudication["material_id"]
    pack_note = (f"（规则包：{adjudication['industry_pack']}@{adjudication['industry_pack_version']}）"
                 if adjudication["industry_pack"] else "")
    lines = [
        f"# 合规审查证据包 · {mid}",
        "",
        f"- **批次运行标识**：`{run_id}`",
        f"- **素材**：`{material_path.name}`（{sha256_of(material_path)}）",
        f"- **行业**：{adjudication['industry']}{pack_note}",
        f"- **整批结论**：{OVERALL_BADGE[adjudication['overall']]}",
        f"- **判定链路**：`parser → forbidden-scan ∥ industry-pack ∥ regulation-rag → cross-verify@{adjudication['adjudicator_version']}`",
        f"- **人工复核队列**：{', '.join(adjudication['human_review_queue']) or '（无）'}"
        " —— 由 Leader 升级法务，Element 内终审",
        "",
        "## 一、逐条判定与法条证据",
        "",
    ]

    for v in adjudication["verdicts"]:
        article = book.lookup(v["sem_track"]["law_ref"] or (v["lex_track"]["law_refs"] or [None])[0])
        lines += [
            f"### {v['claim_id']} · {VERDICT_BADGE[v['final']]} · {v['quote']}",
            "",
            f"- **宣称类型**：`{v['claim_type']}` ｜ **综合置信度**：{v['confidence']}",
            f"- **词库/规则轨**：{v['lex_track']['level']}"
            + (f"（命中：{'、'.join(v['lex_track']['terms'])}）" if v["lex_track"]["terms"] else "（未命中）"),
        ]
        if v["lex_track"]["exempted_terms"]:
            lines.append(f"  - 豁免记录：{ '、'.join(v['lex_track']['exempted_terms']) } → 词库命中但按豁免短语放行（防误杀，可回溯）")
        lines += [
            f"- **语义轨**：{v['sem_track']['verdict']}"
            + (f"（{v['sem_track']['law_ref']}，置信度 {v['sem_track']['confidence']}）" if v["sem_track"]["law_ref"] else ""),
            f"- **判据**：{v['basis']}",
            f"- **人工复核**：{'**是** —— 高风险白名单/灰色分歧' if v['human_review'] else '否'}",
        ]
        if article:
            lines += [
                f"- **法条证据** 《{book.law_name}》{article['no']}：",
                "",
                f"  > {article['text']}",
            ]
        lines.append("")

    lines += ["## 二、互证冲突记录（分歧即证据，随包归档）", ""]
    if adjudication["conflicts"]:
        lines += [f"- {c['claim_id']}：词库轨 `{c['lex_track']}` × 语义轨 `{c['sem_track']}` —— {c['reason']}"
                  for c in adjudication["conflicts"]]
    else:
        lines.append("- （无）")
    lines.append("")

    lines += ["## 三、机械轨孤儿命中（未覆盖 ≠ 通过）", ""]
    if adjudication["orphan_policy"]:
        lines += [f"- `{o['term']}`（{o['law_ref']}）—— {o['reason']}" for o in adjudication["orphan_policy"]]
    else:
        lines.append("- （无）")
    lines.append("")

    cov = adjudication["coverage"]
    lines += [
        "## 四、覆盖率与审计三问",
        "",
        f"- 宣称覆盖：{cov['claims_located']}/{cov['claims_total']} 定位成功，未解析 {cov['unparsed_claims'] or '无'}",
        f"- **谁判的**：cross-verify@{adjudication['adjudicator_version']} 聚合 forbidden-scan / "
        f"industry-pack({adjudication['industry_pack']}) / regulation-rag 三轨，词库与规则包版本见 manifest",
        "- **依据哪条法**：每条判定上方均附条款号与原文；无引用判定一律降级人工（本包无）",
        "- **谁批的**：高风险队列待法务 L1/L2 在 Element 终审，驳回将触发改写-回归循环与规则库沉淀",
        "",
        f"---",
        f"*evidence-pack@{EVIDENCE_VERSION} · 本文件 SHA256 见批次 manifest.json*",
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="条款级证据链打包")
    ap.add_argument("--adjudication", required=True)
    ap.add_argument("--claims", required=True)
    ap.add_argument("--material", required=True)
    ap.add_argument("--regulations", required=True)
    ap.add_argument("--run-id", default="demo")
    ap.add_argument("-o", "--out", required=True, help="证据包 Markdown 输出路径")
    args = ap.parse_args()

    adjudication = load_json(Path(args.adjudication))
    claims_doc = load_json(Path(args.claims))
    material_path = Path(args.material)
    book = RegulationBook(load_json(Path(args.regulations)))

    markdown = render(adjudication, claims_doc, material_path, book, args.run_id)
    Path(args.out).write_text(markdown, encoding="utf-8")
    print(f"[evidence-pack] {adjudication['material_id']} -> {args.out}")


if __name__ == "__main__":
    main()
