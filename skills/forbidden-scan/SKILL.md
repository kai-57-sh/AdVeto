---
name: forbidden-scan
description: 违禁词机械扫描 Skill（确定性轨）：零依赖 Aho-Corasick 多模式匹配，毫秒级筛查违禁词库并按豁免短语防误杀，输出携带词库版本与 SHA256 的命中清单。需要确定性、可复现的违禁词检测时使用。
---

# forbidden-scan · 违禁词机械扫描

## 用途

对素材全文做确定性违禁词筛查：一次遍历命中全部词条，词库可平滑扩展到数十万条
（复赛接入天池违禁词数据集 + Sensitive-lexicon 76 万词组）。与语义轨并行，构成双轨互证的第一轨。

## 输入 / 输出

- 输入：素材文本（或 claims.json 附带原文）＋ 词库 CSV（`data/lexicons/`）
- 输出：`hits-{material}.json`：逐条命中 `{term, category, severity, law_ref, span, excerpt, exempt, exempt_by}` ＋ 词库版本/SHA256 ＋ 汇总

## 调用条件

- 与 regulation-rag **并行**执行（双轨）；行业规则包命中由 cross-verify 叠加，本 Skill 只扫通用词库
- 本地即可运行：`python3 skills/forbidden-scan/scripts/lexicon_scan.py --text <素材> --lexicon <词库>`

## 依赖工具

纯 Python 标准库（自研 AC 自动机），零 LLM、零外部 API —— 成本为零、结果永远可复现

## 失败处理

- 词库 CSV 列结构校验失败即拒绝启动（fail-fast）
- 词库哈希与上次运行不一致时回退上版词库并告警，防止静默错判

## 安全边界

纯确定性组件：同一输入 + 同一词库 → 同一输出，可直接进入 benchmark 与审计证据链；
谐音/拆字变体不在本轨能力内，由语义轨兜底（这正是双轨存在的原因）

## 复用价值

★★★ 即 wordscheck 类产品的能力，外加其没有的**版本化治理与豁免机制**（"第一时间"不再误杀"第一"）；
任何词库驱动检测场景（舆情、弹幕、招采敏感词）即插即用

## 与协同流程的关系

GeneralCompliance Worker 调用；hits 与语义轨 judgments 在 cross-verify 处汇合互证。
豁免机制在 batch-0801 上实测消除朴素词库误报（见 `out/manifest.json` 的 fp_eliminated 字段）
