# AdVeto 架构说明

## 1. 总体拓扑

```
Admin（市场专员/提交方）
  │  Element 发起批次：审查 batch-0801，MinIO 路径 …
  ▼
Manager（只管理不执行）── 规则库热刷新（Skill 下发通道）
  │  语义选队 → 生成 spec.md → @Leader                     ┌─────────────┐
  ▼                                                        │ Human 法务   │
compliance-review Team                                     │ L1 全局/L2 团队 │
  ┌─ Leader Room：Manager + Admin + Leader（接单/升级/汇报） └─────────────┘
  ├─ Team Room：Leader + 6 Workers + 法务 L2（执行与终审，Manager 不入场 = 委派边界）
  └─ Worker Room：冲突双方 + Leader（仲裁密谈）

五节点 DAG：解析 →（通用双轨 ∥ 行业专审）→ 交叉验证 → 证据链
```

三个确定性组件（forbidden-scan / cross-verify / evidence-pack）已在本仓库实现并离线运行；
regulation-rag 在线模式已实现并实测（OpenAI 兼容 API，含条款溯源校验与降级兜底）；
claim-extract 与 rewrite-guard 的在线化在复赛接入。

## 2. AgentTeams 五能力映射

| 赛题能力 | 框架机制（官方文档核实） | 本方案落地 |
|---|---|---|
| 角色编排 | Worker CRD（identity/soul/agents 三 MD）+ Team CRD + Human 三级权限（房间邀请+groupAllowFrom） | `agents/adveto-setup.yaml` 声明式定义全部角色；parser/rewriter 的 channelPolicy 禁止法务直连执行层 |
| 任务拆解 | Project 之外禁裸任务；Leader 建 DAG、taskflow 原子派单 | 固化五节点 DAG；驳回走 Leader"针对性修复任务"决策选项 |
| 上下文传递 | Team Room timeline 全量共享 + MinIO 文件 + TeamHarness 五 MCP | 判定摘要进 timeline，claims/verdicts 大 JSON 走 MinIO；**双轨分目录写结论互不可见，取齐后互证（防锚定偏差）** |
| 协同执行 | 多 Worker 并行（仅当不写相同结果/目录时）；人工可中途插话；QwenPaw 热同步 | 通用/行业/语义三轨并行；法务 Element 插话即改判 |
| 状态追踪 | Worker/Team CR status（phase/lastHeartbeat/readyWorkers）+ 任务 meta.json 状态机 + AgentLoop Trace | 批次状态房间可视化；判定 Trace 含 agent/模型/规则库版本/耗时；心跳旁路，控制器宕机不降级 |

## 3. 端到端闭环（8 环节全覆盖）

**常规件**：素材上传（输入）→ Manager 建队、Leader 拆 DAG（拆解）→ claims/verdicts 经 MinIO 流转、
timeline @下游（传递）→ 词库 × RAG × 行业包三轨调用（调用）→ cross-verify 互证（验证）→
证据包逐条挂法条原文（证据）→ AUTO_PASS 抄送 L1 备案（审批）→ 案例归档向量库（沉淀）。

**异常件（现场演示桥段）**：医疗器械稿"有效率 98%" → 行业轨 BLOCK × 语义轨灰色 = **互证冲突** →
GREY_REVIEW → Leader @法务 L2 依证据包驳回 → 针对性修复任务 → Rewriter 只改违规句 →
cross-verify 对 v1/v2 做 **diff 回归只审改动点** → 引入新违规则回滚 v1 判定快照 →
v2 证据包 → 法务复审 PASS（回滚）→ 驳回理由触发 **rule-evolution**：词库草稿 → 双人审批 →
v1.3.0 发布 → Manager 热刷新下发，下批次即刻生效、支持版本回滚（沉淀）。

## 4. 数据模型（复赛 PG）

```sql
regulation_chunks(id, law_name, article_no, article_text, effective_date, industry, embedding vector(1024));
cases(案号, 罚款金额, 违规宣称, 关联法条, embedding);                    -- 处罚案例库
task(id, room_id, material_uri, status, dag_node, judgments jsonb,
     risk_level, rule_versions jsonb);                                    -- 共享状态
review_memory(素材span, 机器原判, 人工改判, 理由, embedding);              -- Agent 记忆
lexicon_versions(version, sha256, changelog, released_by, released_at);   -- 规则库治理
```

RAG 四选二落地 **3 项**：知识库 RAG（pgvector+tsvector 混合检索）、共享状态管理（task 表 + 房间黑板）、
Agent 记忆存储（review_memory → few-shot 改判检索，误杀率随运营单调下降）。

## 5. 技术栈与可替换性

| 组件 | 用在哪 | 为什么必要 | 可替换方案 / 迁移成本 |
|---|---|---|---|
| AgentTeams | 协同基点（硬性要求） | 角色/房间/审批/热刷新一体化 | — |
| PG14+pgvector+pgaudit | RAG+共享状态+审计三合一 | 一库三用最省运维 | PolarDB-PG 近零迁移 |
| Higress 开源版 | LLM 统一入口、按 Agent 限流、MCP 托管 | 防单 Agent 打爆配额；零凭证架构 | LiteLLM 0.5 人日 |
| Nacos 3.2 AI Registry | Skill/词库版本化、灰度、热刷新 | Skill 治理 25% 权重的运行载体 | Git+env 可替但失热刷新审计 |
| RocketMQ 5 | 生产拓扑批量异步、事务消息 | 判定落库+事件最终一致 | 复赛 Redis Stream，升级路径 2–3 人日 |
| LoongSuite + AgentScope Studio | Trace（OTel GenAI 语义）/Token 可视化 | trace_id 写入证据包实现判定可回放 | Langfuse 0.5 人日 |

## 6. 可观测

Trace：素材 Task 为根 Span，LLM=`gen_ai.inference`（含 token/input_cost）、RAG=retrieval span（带 chunk id）、
Skill=tool span；**trace_id 写入证据包 manifest——每条判定可回放到 Span**。
Metrics：业务四项（拦截率/误杀率 vs 基线、灰色占比、驳回轮次、端到端时延）+ 系统四项（Skill P95、token 成本/素材、词库版本分布、双轨分歧率）。
