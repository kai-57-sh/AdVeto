---
name: regulation-rag
description: 法规 RAG 判定 Skill（语义轨）：pgvector 条款检索 + LLM 逐条判定，每条判定强制附法条条款号与原文，无引用即自动降级人工。需要对宣称做语义级合法性判定时使用。
---

# regulation-rag · 法规 RAG 判定

## 用途

对每条宣称做语义级判定：检索《广告法》及行业法规条款（pgvector HNSW × tsvector 混合检索重排），
由判定模型（temperature=0）逐条输出 违规/通过/灰色 三值判定 + 法条号 + 原文引用 + 理由。

## 输入 / 输出

- 输入：`claims.json` ＋ 行业路由（决定检索过滤条件）
- 输出：`judgments: [{claim_id, verdict: violation|pass|grey, law_ref, confidence, reason}]`
  （样例见 `rag-track/`；在线实跑见 `out-online/rag-track-*.json`）

## 调用条件

- 与 forbidden-scan 并行执行；判定必须可回查到条款原文，否则该条自动降级人工
- 两种运行形态（均已验证）：
  - **在线推理**：`scripts/rag_judge.py`（OpenAI 兼容 API，零第三方依赖；.env 配置 LLM_*），
    已用 gpt-5.6-luna 实测——三素材全部正确拦截、条款引用可溯源（见 `data/samples/batch-0801/out-online/`）
  - **样例回放**：批次内预置判定（`data/samples/batch-0801/rag-track/`），保证确定性基准可复现
- 复赛部署：PG14+pgvector，`regulation_chunks(id, law_name, article_no, article_text, industry, embedding vector(1024))`，bge-m3 向量化；本 Skill 的 Prompt/溯源校验/降级逻辑直接复用

## 依赖工具

OpenAI 兼容 API（gpt-5.6-luna 已验证 / qwen3.5-plus 经 Higress 统一入口与限流）、PG/pgvector（兼容 PolarDB-PG）、bge-m3

## 溯源与降级（在线模式实现要点）

- Prompt 注入法规条款原文，要求 law_ref 只能从中选取
- 返回逐条校验：条款号在法规库反查命中才采信，否则强制 grey 并标注"引用无法溯源，自动降级人工"
- HTTP/解析失败重试后仍失败 → 全部宣称降级人工（流水线不崩溃、不放行）

## 失败处理

- 检索相似度低于阈值 → 返回 EMPTY → 触发"无引用即降级人工"
- 超时重试 1 次后退避；连续失败降级 BM25 全文检索；再失败标记 TOOL_DEGRADED 转人工

## 安全边界

温度 0；判定必含可验证法条 ID，由 cross-verify 反查原文防幻觉；本 Skill 无放行权——
灰色只能交人工，高风险项机器永不放行（单向棘轮）

## 复用价值

★★ 换知识库即成另一套合规判定：HR 招聘话术合规、进出口商品标签合规、招投标废标条款判定

## 与协同流程的关系

GeneralCompliance Worker 调用；judgments 与词库 hits 在 cross-verify 互证。
判定摘要进房间 timeline，完整 JSON 走 MinIO，保证上下文干净
