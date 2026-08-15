# AdVeto

**送审前的「AI 律师」—— 营销素材合规审查多 Agent 流水线**

**Ad**（广告）× **Veto**（否决）：每一份违规素材，都在送审前被否决。

`License: Apache-2.0` · `Python 3.9+ 零第三方依赖` · `AgentTeams 原生` · `三轨互证` · `条款级证据链`

---

## 为什么做这件事

品牌每份营销素材（推文 / 电商详情页 / 直播口播稿 / 落地页）投放前，都要法务按《广告法》
与行业规范逐字核对：单稿 2-4 小时、量大只能抽检、驳回-改稿循环 2-5 轮。2025 年前三季全国
互联网违法广告案 22185 件、罚没 1.11 亿元；腾讯广告 2026 年起对高拒审率广告主**按条计量罚款**
——违规已是可精确计算的经营成本。

平台侧早已 AI 化（巨量引擎审核效率 +75%），但那是"裁判"；**企业送审前这一侧仍是人工空白**。
AdVeto 补上这一段：分钟级产出「三灯判定 + 条款级法条证据链 + 保留卖点的合规改写稿」。

## 60 秒开始（零依赖、零密钥）

```bash
git clone https://github.com/kai-57-sh/AdVeto && cd AdVeto
make demo            # 确定性模式：三份样例素材全链路审查 -> data/samples/batch-0801/out/

cp .env.example .env # 可选：配置任一 OpenAI 兼容端点（已实测 gpt-5.6-luna）
make demo-online     # 在线推理模式 -> out-online/
```

确定性模式输出（真实运行）：

```
素材    行业              规则包       结论          宣称  BLOCK  灰色  人工队列
S1    food_health     food      AUTO_BLOCK    5    4     1    5
S2    finance         finance   AUTO_BLOCK    5    2     1    3
S3    medical_device  pharma    AUTO_BLOCK    5    4     1    5

防误杀：豁免机制在本批消除词库误报 1 条（朴素词库基线 -> 双轨管线）
```

三份样例对应三个关键演示：**S1** 保健食品功效宣称（第 18 条）；**S2** 金融收益保证（第 25 条）
+ "第一时间放款"豁免防误杀；**S3** 医疗器械疗效数据（第 16 条）+ "医用级"互证冲突升级法务。

## 一图看懂

```
Admin（市场专员）──Element──▶ Manager（只管理不执行）
                                │ 语义选队 → 生成 spec → @Leader
                                ▼
                 compliance-review Team（Manager 不入场 = 委派边界）
                 Leader ──五节点 DAG──▶ ① Parser 宣称抽取
                                      ├▶ ② General：违禁词 AC 自动机 ∥ 法规 RAG（分目录互不可见）
                                      ├▶ ③ Industry：行业规则包（pharma/food/finance）
                                      ├▶ ④ CrossValidator：三轨互证 → 三灯分级
                                      └▶ ⑤ Curator：条款级证据包 + SHA256 manifest
                 GREY / 高风险 ──@──▶ 法务 L1/L2（Human，Element 终审）
                 驳回 ──▶ Rewriter 最小改写 ──▶ diff 回归复审（只审改动点）
                 改判 ──▶ 规则草稿 ──▶ 双人审批 ──▶ 版本化发布 ──▶ 热刷新生效
```

三灯分级：`AUTO_PASS`（放行抄送备案）/ `AUTO_BLOCK`（拦截进入改写循环）/ `GREY_REVIEW`（升级法务仲裁）。

## 为什么不是"高级正则 + RAG"

1. **双轨互证是架构属性**：词库轨与语义轨分目录独立判定、取齐后互证——利用 AgentTeams
   "不写相同目录才可并行"的真实约束实现信息隔离，防误杀不靠提示词祈求
2. **无引用即降级**：每条判定强制附法条条款号与原文，在线模式逐条反查校验，溯源失败强制转人工
3. **单向棘轮**：机器只能升级风险，不得自行放行高风险项；PASS 不进人工队列
4. **未覆盖 ≠ 通过**：Parser 漏抽的机械轨命中（孤儿策略）强制 GREY——合规场景的责任边界
5. **规则库治理闭环**：改判 → 草稿 → 双人审批 → 版本化发布/回滚 → 热刷新；词库带 SHA256 可审计

## 八个可复用 Skill

| Skill | 一句话 | 状态 |
|---|---|---|
| `claim-extract` | 多模态素材 → 统一宣称清单（未覆盖 ≠ 通过） | 复赛在线化 |
| `forbidden-scan` | AC 自动机毫秒级词库筛查 + 豁免防误杀 | ✅ 可运行 |
| `regulation-rag` | 条款检索 + 语义判定（溯源校验 + 降级兜底） | ✅ 在线已实测 |
| `industry-pack` | 行业规则包插件：换包即换行业 | ✅ 可运行 |
| `cross-verify` | 三轨互证 → 三灯分级 + 人工队列 | ✅ 可运行 |
| `evidence-pack` | 条款级证据包 + SHA256 manifest | ✅ 可运行 |
| `rewrite-guard` | 保留卖点最小改写 + diff 回归复审 | 复赛在线化 |
| `rule-evolution` | 规则库人审-版本化-灰度-热刷新闭环 | 复赛 Nacos 化 |

每个 Skill 九要素文档见 `skills/*/SKILL.md`；行业规则包契约见 `skills/industry-pack/packs/`
（pharma / food / finance 首发，欢迎 PR 新行业包）。

## 目录结构

```
AdVeto/
├── agents/adveto-setup.yaml    # AgentTeams 声明式部署（Manager+7 Worker+Team+2 Human，一键 apply）
├── skills/                     # 8 个 Skill（Agent Skills 规范，含可运行脚本与规则包数据）
├── contracts/                  # 数据契约（JSON Schema ×2 + MCP 工具契约 ×3）
├── data/
│   ├── regulations/            # 广告法条款切条（RAG 库种子，Prompt 溯源约束的来源）
│   ├── lexicons/               # 种子违禁词库（CSV，带可复现 SHA256）
│   └── samples/batch-0801/     # 样例批次 + 双模式运行证据（out/ 确定性、out-online/ 在线）
├── docs/                       # architecture.md · agent-identity.md（附录 A 风格清单）
├── scripts/                    # run_pipeline.py（运行入口）· build_packages.py
├── competition/                # GOAI 大赛参赛材料（作品简介 / 答辩讲稿）
├── Makefile · docker-compose.yml · .env.example
└── packages/                   # make packages 产物（Worker 技能 ZIP，构建生成）
```

## 部署到 AgentTeams（复赛形态）

```bash
bash <(curl -sSL https://hiclaw.io/install.sh)   # 5 分钟安装（Docker + 1 个 LLM Key）
make deploy                                      # = make packages + agentteams-apply -f agents/adveto-setup.yaml
# 打开 Element（http://127.0.0.1:18088）→ 向 manager 发 DM：审查 batch-0801
```

## 路线图

- [x] 确定性核心（扫描 / 仲裁 / 证据链）离线可运行 + 双模式运行证据
- [x] 法规 RAG 在线推理实测（OpenAI 兼容端点，条款溯源校验）
- [ ] 法规全量切条入库（pgvector）+ 天池违禁词集 / Sensitive-lexicon 词库扩充
- [ ] 200 条公开 benchmark（含 20 条语义边界样本）vs wordscheck 同词库基线
- [ ] AgentTeams 集群端到端（Element 审批 / 热刷新桥段）+ LoongSuite 观测（OTel GenAI）
- [ ] 教育 / 房产 / 酒类行业包与规则包社区生态

## License

Apache-2.0 — 审查骨架、行业规则包、benchmark 与全套 AgentTeams 声明式定义均可自由复用。
