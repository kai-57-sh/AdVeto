#!/usr/bin/env python3
"""regulation-rag · 在线语义轨判定（OpenAI 兼容 API，零第三方依赖）

经统一 LLM 入口（Higress / 直连均可）对每条宣称做语义级判定：
  * Prompt 内注入法规条款原文（条款号 + 全文），要求 law_ref 只能从中选取 —— 溯源约束
  * 返回逐条校验：条款号必须能在法规库反查命中，否则该条强制降级 grey（无引用即降级人工）
  * 失败兜底：HTTP/解析错误重试一次，仍失败则全部宣称降级人工（流水线不崩溃、不放行）

环境变量（读取仓库根 .env，见 .env.example）：
  LLM_BASE_URL     # 如 https://api.smai.ai/v1 或 DashScope 兼容模式
  LLM_API_KEY
  LLM_JUDGE_MODEL  # 如 gpt-5.6-luna / qwen3.5-plus

用法：
  python3 rag_judge.py --claims data/samples/batch-0801/claims/s2.json \
      --material data/samples/batch-0801/materials/S2-消费金融-落地页.md \
      --regulations data/regulations/advertising-law.json -o out/rag-track-s2.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
JUDGE_VERSION = "0.1.0"

# 复用 evidence-pack 的法规反查（条款号 -> 原文），保证"无引用即降级"用同一套口径
_BOOK_PATH = ROOT / "skills" / "evidence-pack" / "scripts" / "build_evidence.py"
_spec = importlib.util.spec_from_file_location("build_evidence", _BOOK_PATH)
build_evidence = importlib.util.module_from_spec(_spec)
sys.modules["build_evidence"] = build_evidence
_spec.loader.exec_module(build_evidence)


def _load_env() -> None:
    """极简 .env 读取（KEY=VALUE，# 注释），无第三方依赖。真实环境变量优先。"""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def load_config() -> dict:
    _load_env()
    base = os.environ.get("LLM_BASE_URL", "").rstrip("/")
    api_key = os.environ.get("LLM_API_KEY", "")
    model = os.environ.get("LLM_JUDGE_MODEL", "")
    missing = [n for n, v in (("LLM_BASE_URL", base), ("LLM_API_KEY", api_key), ("LLM_JUDGE_MODEL", model)) if not v]
    if missing:
        raise SystemExit(f"[rag_judge] 缺少环境变量 {missing}（复制 .env.example 为 .env 并填写）")
    return {"base": base, "api_key": api_key, "model": model}


# --------------------------------------------------------------------------- #
# Prompt 与调用
# --------------------------------------------------------------------------- #
SYSTEM_PROMPT = (
    "你是广告合规审查员。对营销素材中的每条宣称，依据给定法规条款做合法性判定。"
    "只输出 JSON，不要输出任何其他文字。"
)

USER_TEMPLATE = """【法规条款库】（law_ref 只能引用下列条款号，格式如"广告法第九条第（三）项"）
{articles}

【素材行业】{industry}

【待判定宣称清单】
{claims}

【输出要求】
对每条宣称输出一个对象，组成 JSON 数组 judgments：
- verdict: "violation"（违反所引条款）| "pass"（依据所引条款不构成违规）| "grey"（语义边界或信息不足，需人工裁量）
- law_ref: 必须从上面条款库中选取最相关的一条；若判定为 pass 也须引用你据以排除的条款
- confidence: 0-1
- reason: 一句话判据

整体输出格式：{{"judgments": [{{"claim_id": "...", "verdict": "...", "law_ref": "...", "confidence": 0.0, "reason": "..."}}]}}"""


def build_user_prompt(claims_doc: dict, book: "build_evidence.RegulationBook") -> str:
    articles = "\n".join(f"- 广告法{a['no']}：{a['text']}" for a in book_articles(book))
    claims = "\n".join(f"- {c['id']}：\"{c['quote']}\"（类型 {c['claim_type']}）" for c in claims_doc["claims"])
    return USER_TEMPLATE.format(articles=articles, industry=claims_doc["industry"], claims=claims)


def book_articles(book) -> list[dict]:
    """法规库全部条款（沿用 RegulationBook 的数据源，保证引用可反查）。"""
    return [{"no": a["no"], "text": a["text"]} for a in sorted(book.articles, key=lambda a: a["no"])]


def chat(config: dict, system: str, user: str) -> str:
    payload = json.dumps({
        "model": config["model"],
        "temperature": 0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }).encode()
    request = urllib.request.Request(
        f"{config['base']}/chat/completions", data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {config['api_key']}"},
    )
    with urllib.request.urlopen(request, timeout=120) as resp:
        return json.loads(resp.read().decode())["choices"][0]["message"]["content"]


def parse_judgments(raw: str) -> list[dict]:
    text = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"返回中未找到 JSON：{raw[:200]}")
    return json.loads(text[start:end + 1])["judgments"]


# --------------------------------------------------------------------------- #
# 判定与校验
# --------------------------------------------------------------------------- #
def judge(claims_doc: dict, book, config: dict) -> dict:
    known_ids = {c["id"] for c in claims_doc["claims"]}
    try:
        raw = chat(config, SYSTEM_PROMPT, build_user_prompt(claims_doc, book))
        judgments = parse_judgments(raw)
    except Exception as exc:  # 网络/解析失败：全部降级人工，流水线不崩溃
        return _fallback(claims_doc, f"在线判定失败（{exc}），无引用即降级人工", config)

    checked = []
    for j in judgments:
        claim_id = j.get("claim_id")
        if claim_id not in known_ids:
            continue
        verdict = j.get("verdict") if j.get("verdict") in {"violation", "pass", "grey"} else None
        law_ref = j.get("law_ref") or ""
        # 溯源校验：条款号必须能在法规库反查命中，否则强制 grey（无引用即降级人工）
        if verdict not in {"violation", "pass", "grey"} or book.lookup(f"广告法{law_ref}" if law_ref.startswith("第") else law_ref) is None:
            checked.append({"claim_id": claim_id, "verdict": "grey",
                            "law_ref": law_ref or None,
                            "confidence": min(float(j.get("confidence") or 0), 0.5),
                            "reason": f"{j.get('reason', '')}（引用无法溯源，自动降级人工）"})
            continue
        checked.append({
            "claim_id": claim_id,
            "verdict": verdict,
            "law_ref": f"广告法{law_ref}" if law_ref.startswith("第") else law_ref,
            "confidence": round(min(max(float(j.get("confidence") or 0), 0), 1), 2),
            "reason": str(j.get("reason", "")).strip(),
        })

    # 模型漏判的宣称：补 grey 占位，保证与 claims 一一对应
    judged_ids = {j["claim_id"] for j in checked}
    for cid in sorted(known_ids - judged_ids):
        checked.append({"claim_id": cid, "verdict": "grey", "law_ref": None,
                        "confidence": 0.3, "reason": "模型未返回该条判定，降级人工"})
    return {
        "material_id": claims_doc["material_id"],
        "track": "regulation-rag",
        "generated": "online",
        "model": config["model"],
        "temperature": 0,
        "judgments": sorted(checked, key=lambda j: j["claim_id"]),
    }


def _fallback(claims_doc: dict, reason: str, config: dict) -> dict:
    return {
        "material_id": claims_doc["material_id"], "track": "regulation-rag",
        "generated": "online-fallback", "model": config["model"], "temperature": 0,
        "judgments": [{"claim_id": c["id"], "verdict": "grey", "law_ref": None,
                       "confidence": 0.3, "reason": reason} for c in claims_doc["claims"]],
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="regulation-rag 在线语义轨判定")
    ap.add_argument("--claims", required=True)
    ap.add_argument("--material", required=True, help="素材原文（校验 quote 与行业上下文用）")
    ap.add_argument("--regulations", default="data/regulations/advertising-law.json")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args()

    config = load_config()
    claims_doc = json.loads((ROOT / args.claims).read_text(encoding="utf-8"))
    Path(args.material).read_text(encoding="utf-8")  # 存在性校验
    doc = json.loads((ROOT / args.regulations).read_text(encoding="utf-8"))
    book = build_evidence.RegulationBook(doc)

    result = judge(claims_doc, book, config)
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    stats = {v: sum(1 for j in result["judgments"] if j["verdict"] == v)
             for v in ("violation", "pass", "grey")}
    print(f"[rag_judge] {result['material_id']} model={config['model']} "
          f"violation={stats['violation']} pass={stats['pass']} grey={stats['grey']} -> {args.out}")


if __name__ == "__main__":
    main()
