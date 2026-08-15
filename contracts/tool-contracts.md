# MCP / 工具集成契约

> Skill = 任务能力抽象层（教 Agent 怎么做），MCP = 工具连接层（供工具调用能力）。
> 初赛以内部 HTTP JSON 契约实现（Schema 即 MCP inputSchema）；迁移 MCP 只需 FastMCP 包装 +
> 注册 Nacos MCP Registry，约 **0.5–1 人日/工具**，调用方零改动（见文末迁移路径）。

## 通用约定

- **鉴权**：每 Agent 经 Higress 持独立 API Key（consumer 身份），工具调用可归责到 Agent；
  人类终审以用户身份在 Element 内操作并签名，Agent 不可代签
- **审计**：全部调用记录 `调用方 Agent / 工具 / 参数摘要 / 结果摘要 / retrieval_id / 时间戳`，写入 pgaudit 链路
- **幂等**：读操作天然幂等；写操作以 `task_id + version` 作幂等键

## T1 · compliance.forbidden_scan（违禁词扫描）

| 项 | 契约 |
|---|---|
| 入口 | `POST /scan` |
| 参数 Schema | `{ "texts": string[], "lexicon_version": string, "industry": "food"\|"finance"\|"pharma"\|"general" }` |
| 返回 | `{ "hits": [{"rule_id","category","span","severity","exempt","exempt_by"}], "lexicon_hash", "elapsed_ms" }` |
| 权限 | 全 Agent 只读 |
| 重试/幂等 | 本地毫秒级，免重试、天然幂等 |
| 降级 | 核心轨不降级（本地组件） |
| 失败语义 | 词库哈希校验不符 → 拒绝执行并回退上版（不产出结果，绝不静默放行） |

## T2 · rag.regulation_search（法规条款检索）

| 项 | 契约 |
|---|---|
| 入口 | `POST /search` |
| 参数 Schema | `{ "query": string, "top_k": int≤10, "filters": {"law","industry"} }` |
| 返回 | `{ "chunks": [{"article_no","text","score","source"}], "retrieval_id" }` |
| 权限 | 全 Agent 只读 |
| 重试/幂等 | 500ms 超时 ×2 指数退避；读幂等 |
| 降级 | 向量检索 → BM25 全文 → 本地规则缓存；低相似返回 `EMPTY`（触发"无引用即降级人工"） |
| 失败语义 | `TOOL_DEGRADED` 状态随判定下发，该批次相关宣称全部转人工 |

## T3 · storage.evidence_put（证据归档）

| 项 | 契约 |
|---|---|
| 入口 | MinIO S3 SDK（复赛经 Higress MCP 托管） |
| 参数 Schema | `{ "task_id": string, "manifest": object, "object_key": "evidence/{task-id}/v{n}/*"（白名单 pattern） }` |
| 返回 | `{ "etag", "size", "uri" }` |
| 权限 | 仅 curator Worker 与 Manager（最小权限） |
| 重试/幂等 | 3 次退避；按 `task_id + version` 幂等覆盖 |
| 降级 | 延迟生成并告警（证据缺失 → 不出放行结论） |
| 失败语义 | 素材级快照 `evidence/{task-id}/vN` 对象版本化，支持回滚上一版判定 |

## MCP 迁移路径（复赛）

1. 每工具包一层 `FastMCP` Server（toolschema ← 上表参数 Schema，直接复制）
2. 注册 Nacos 3.2 MCP Registry（stdio/SSE 经 Nacos-MCP-Router 互转）
3. Higress 零代码托管；Worker 侧仅改 `spec.mcpServers[].url` 指向网关
4. 迁移成本：0.5–1 人日/工具，无调用链重设计
