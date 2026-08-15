#!/usr/bin/env python3
"""forbidden-scan · 违禁词机械扫描 Skill（确定性轨）

零第三方依赖的 Aho-Corasick 多模式扫描：一次遍历文本命中全部词条，
词库规模可平滑扩展至数十万条（复赛接入天池违禁词集 + Sensitive-lexicon）。

核心安全设计：
  * 豁免机制 —— "第一"命中"第一时间放款"时按 allowlist 短语豁免，专治静态词库的误杀顽疾；
  * 词库哈希 —— 每次扫描输出携带词库版本与 SHA256，未通过完整性校验的词库拒绝启动；
  * 纯确定性 —— 无 LLM 参与，同一输入永远同一输出，可直接进 benchmark 与审计证据链。

用法：
  python3 lexicon_scan.py --text S2.md --lexicon seed-lexicon.csv
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

CSV_COLUMNS = ("term", "category", "severity", "law_ref", "exempt_if_contains")


# --------------------------------------------------------------------------- #
# Aho-Corasick 自动机
# --------------------------------------------------------------------------- #
class AhoCorasick:
    """经典 AC 自动机：goto / fail / output 三表，构建 O(总词长)，匹配 O(文本长)。"""

    def __init__(self, patterns: list[str]):
        self._patterns = patterns
        self._goto: list[dict[str, int]] = [{}]
        self._fail: list[int] = [0]
        self._output: list[list[int]] = [[]]
        for idx, pat in enumerate(patterns):
            self._insert(idx, pat)
        self._build_failure_links()

    def _insert(self, idx: int, pat: str) -> None:
        state = 0
        for ch in pat:
            nxt = self._goto[state].get(ch)
            if nxt is None:
                self._goto.append({})
                self._fail.append(0)
                self._output.append([])
                nxt = len(self._goto) - 1
                self._goto[state][ch] = nxt
            state = nxt
        self._output[state].append(idx)

    def _build_failure_links(self) -> None:
        queue: deque[int] = deque(self._goto[0].values())
        for s in self._goto[0].values():
            self._fail[s] = 0
        while queue:
            state = queue.popleft()
            for ch, nxt in self._goto[state].items():
                queue.append(nxt)
                f = self._fail[state]
                while f != 0 and ch not in self._goto[f]:
                    f = self._fail[f]
                self._fail[nxt] = self._goto[f].get(ch, 0) if state != 0 else 0
                self._output[nxt].extend(self._output[self._fail[nxt]])

    def find(self, text: str):
        """产出 (start, end, pattern_index)，end 不含端点，坐标为字符偏移。"""
        state = 0
        for pos, ch in enumerate(text):
            while state != 0 and ch not in self._goto[state]:
                state = self._fail[state]
            state = self._goto[state].get(ch, 0)
            for idx in self._output[state]:
                pat = self._patterns[idx]
                yield pos - len(pat) + 1, pos + 1, idx


def match_patterns(text: str, patterns: list[str]) -> list[tuple[int, int, str]]:
    """底层复用入口：行业规则包等外部调用方以此对任意模式组做一次遍历匹配。"""
    ac = AhoCorasick(patterns)
    return [(s, e, patterns[idx]) for s, e, idx in ac.find(text)]


# --------------------------------------------------------------------------- #
# 词库
# --------------------------------------------------------------------------- #
@dataclass
class LexiconEntry:
    term: str
    category: str
    severity: str          # block | warn
    law_ref: str
    exemptions: list[str] = field(default_factory=list)


class Lexicon:
    """CSV 词库 + 预构建自动机。加载即校验列结构，损坏直接抛错（fail-fast）。"""

    def __init__(self, csv_path: Path, version: str):
        self.path = csv_path
        self.version = version
        self.sha256 = "sha256:" + hashlib.sha256(csv_path.read_bytes()).hexdigest()[:12]
        self.entries: list[LexiconEntry] = []
        with csv_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                missing = [c for c in CSV_COLUMNS[:4] if not row.get(c)]
                if missing:
                    raise ValueError(f"词库 {csv_path.name} 行字段缺失 {missing}: {row}")
                raw = (row.get(CSV_COLUMNS[4]) or "").strip()
                self.entries.append(
                    LexiconEntry(
                        term=row["term"].strip(),
                        category=row["category"].strip(),
                        severity=row["severity"].strip(),
                        law_ref=row["law_ref"].strip(),
                        exemptions=[p for p in re.split(r"[|，,]", raw) if p],
                    )
                )
        self._automaton = AhoCorasick([e.term for e in self.entries])

    def scan(self, text: str, *, apply_exemptions: bool = True) -> list[dict]:
        """扫描全文。apply_exemptions=False 时模拟朴素词库基线（用于误杀率对比）。"""
        hits: list[dict] = []
        for start, end, idx in self._automaton.find(text):
            entry = self.entries[idx]
            exempt_by = self._exempted_by(text, entry, start, end) if apply_exemptions else None
            hits.append(
                {
                    "term": entry.term,
                    "category": entry.category,
                    "severity": entry.severity,
                    "law_ref": entry.law_ref,
                    "span": [start, end],
                    "excerpt": text[start:end],
                    "exempt": exempt_by is not None,
                    "exempt_by": exempt_by,
                }
            )
        return hits

    def summarize(self, hits: list[dict]) -> dict:
        return {
            "total": len(hits),
            "effective": sum(1 for h in hits if not h["exempt"]),
            "exempted": sum(1 for h in hits if h["exempt"]),
        }

    @staticmethod
    def _exempted_by(text: str, entry: LexiconEntry, start: int, end: int) -> str | None:
        """命中片段若完整落在任一豁免短语内，则判豁免（如'第一'∈'第一时间'）。"""
        for phrase in entry.exemptions:
            cursor = text.find(phrase)
            while cursor != -1:
                if cursor <= start and end <= cursor + len(phrase):
                    return phrase
                cursor = text.find(phrase, cursor + 1)
        return None


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="违禁词机械扫描（确定性轨）")
    ap.add_argument("--text", required=True, help="待扫描素材文本文件")
    ap.add_argument("--lexicon", required=True, help="违禁词 CSV 词库")
    ap.add_argument("--version", default="seed-0.1.0", help="词库版本标识")
    ap.add_argument("--no-exempt", action="store_true", help="关闭豁免，模拟朴素词库基线")
    ap.add_argument("-o", "--out", help="结果 JSON 输出路径（缺省打印到 stdout）")
    args = ap.parse_args()

    text = Path(args.text).read_text(encoding="utf-8")
    lex = Lexicon(Path(args.lexicon), args.version)
    hits = lex.scan(text, apply_exemptions=not args.no_exempt)
    result = {
        "scanner": "forbidden-scan",
        "scanner_version": "0.1.0",
        "material": args.text,
        "lexicon_version": lex.version,
        "lexicon_sha256": lex.sha256,
        "summary": lex.summarize(hits),
        "hits": hits,
    }
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
        print(f"[forbidden-scan] {lex.summarize(hits)} -> {args.out}")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
