# Agent Identity 清单（参赛手册·附录 A 风格）

> 声明式定义见 `agents/adveto-setup.yaml`（identity → IDENTITY.md，soul → SOUL.md，agents → AGENTS.md，
> 由 AgentTeams Controller 自动生成并推送 Worker）。

| Agent | 身份属性 | 能力边界 | 协同关系 | 失败行为 |
|---|---|---|---|---|
| **Manager**（内置） | qwen3.5-plus · qwenpaw · 只管理不执行 | 不接触素材原文、不做合规判定、不穿透 Team | 上：Admin；下：compliance-leader | Worker Failed → 房间告警 + 指示 Leader 重派 |
| **compliance-leader** 合规组长 | 流程管家 · 无判定权 | 只拆解/派单/聚合/升级，无放行权 | 上：Manager；下：6 Worker；侧：法务 L2 | 超时 → 重派 / 加验证节点 / 替换 DAG |
| **parser** 素材解析员 | qwen3.5-vl-plus · 只抽取不判定 | 低置信标存疑，禁默认放行；禁与法务直连 | 下游：general / industry | OCR 失败 → 未覆盖清单 + 转人工 |
| **general-compliance** 通用审查员 | 双轨执行：词库 × 广告法 RAG | 无引用即自降级人工；灰色只能标记 | 下游：cross-validator | RAG 超时 → 退避 → BM25 降级 → TOOL_DEGRADED |
| **industry-specialist** 行业专审员 | 规则包插件执行者 | 仅限已装载规则包领域；只增不删基线 | 与 general 并行，分目录互不可见 | 未知行业 → 跳过并告警不阻断 |
| **cross-validator** 交叉验证员 | 三轨仲裁 · 只标记不改判 | 单向棘轮：机器只升级风险，不放行高风险项 | 触发法务升级；改稿 diff 回归 | 三方不一致 → 强制人工队列 |
| **rewriter** 合规改写师 | 手术刀式最小改动 | 只动违规句保卖点；事实字段锁定；禁新增宣称 | 接 Leader 修复任务；回归经 cross-validator | 复扫见新违规 → 迭代 ≤2 轮转人工 |
| **curator** 证据链管理员 | 只汇编不判定 | 缺件标 pending，不出放行结论 | 汇聚全员产物 → 证据包 + manifest | 法条反查失败 → 降级人工 |
| **legal-l1**（Human） | 法务合规官 · L1 全局权限 | 规则库/词库变更终审（双人审批批准侧） | 可触达全部角色 | — |
| **legal-l2**（Human） | 法务审核员 · L2 团队权限（compliance-review） | 高风险件与灰度分歧终审；Element 内逐条裁决、可中途插话 | Team Room 内 @Leader/Workers | 24h 未审 → 提醒 + 批次挂起（不阻塞他批） |

**通信权限设计**：Manager 不入 Team Room（委派边界）；parser/rewriter 经 channelPolicy 拒绝法务 DM
（执行层意见一律经 Leader 转达，保证审批链单一）；法务 L2 仅入合规 Team 房间。
