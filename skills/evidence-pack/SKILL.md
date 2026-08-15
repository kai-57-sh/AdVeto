---
name: evidence-pack
description: 条款级证据链打包 Skill：把仲裁结果渲染为每条判定可回放到法条原文的审计证据包（Markdown+manifest，SHA256 锚定防篡改），并回答审计三问。需要可审计结论包或合规证据沉淀时使用。
---

# evidence-pack · 条款级证据链打包

## 用途

把终判渲染为面向法务与监管审计的证据包：逐条"原文定位 + 法条条款号 + 法条原文 + 判定 + 置信度 +
人工标记"，附互证冲突记录、孤儿命中（未覆盖 ≠ 通过）、覆盖率与审计三问。

## 输入 / 输出

- 输入：adjudication JSON ＋ claims ＋ 素材原文 ＋ 法规条文集（`data/regulations/`）＋ run_id
- 输出：`evidence-{material}.md` ＋ 批次 `manifest.json`（全部产物 SHA256、词库/规则包版本、汇总统计）

## 调用条件

终判产生后由 Curator Worker 执行；本批产物见 `data/samples/batch-0801/out/`（真实运行证据）

## 依赖工具

纯 Python 标准库（hashlib 锚定、markdown 渲染）；复赛版本叠加 reportlab 出 PDF 与素材定位截图

## 失败处理

法条反查失败（法规库缺条）→ 该判定标记 `law_ref_missing` 并强制降级人工；
截图服务失败降级为文本 span 定位

## 安全边界

素材与判定以 SHA256 一一锚定，事后篡改可检测；证据包只汇编不判定，缺件标 pending 不出放行结论

## 复用价值

★★★ 一切"可审计结论包"场景：等保整改证据、临床质控报告、招投标符合性自检报告

## 与协同流程的关系

Curator 汇聚全员产物打包；法务在 Element 内依证据包逐条终审；
驳回-改判记录回流 rule-evolution，形成"证据 → 经验"闭环
