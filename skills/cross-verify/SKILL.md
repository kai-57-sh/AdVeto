---
name: cross-verify
description: 交叉验证与三灯分级 Skill：融合词库轨/行业轨/语义轨三路证据做确定性仲裁，产出 AUTO_PASS/AUTO_BLOCK/GREY_REVIEW 三灯终判、互证冲突记录与人工复核队列。需要多源证据仲裁或防误杀防漏检时使用。
---

# cross-verify · 交叉验证与三灯分级

## 用途

对每条宣称融合三路证据（词库轨 × 行业轨 × 语义轨）做**确定性仲裁**，输出：
三灯终判、判据说明、互证冲突记录、高风险人工复核队列、覆盖率与孤儿命中。

## 输入 / 输出

- 输入：claims（quote 定位）＋ 合并后的机械轨 hits ＋ 语义轨 judgments ＋ 行业（高风险路由）
- 输出：`adjudication-{material}.json`：`overall ∈ {AUTO_PASS, AUTO_BLOCK, GREY_REVIEW}` ＋
  逐条 verdicts ＋ conflicts ＋ orphan_policy ＋ human_review_queue

## 调用条件

- 双轨完成后**必经**；本地运行：`python3 skills/cross-verify/scripts/adjudicate.py ...`（见脚本 docstring）

## 依赖工具

纯 Python 标准库（复用 forbidden-scan 的 AC 底层做规则包展开）；无 LLM

## 仲裁原则（单向棘轮）

1. 双轨同判违规 → BLOCK　2. 任一轨违规+另一轨告警 → BLOCK　3. 单轨违规 → BLOCK＋复核抽样
4. 词库 block × 语义 pass → GREY（互证冲突）　5. 任一轨 grey / 语义无判定 → GREY（无引用即降级人工）
6. 双轨皆过 → PASS（豁免命中记录在案）

## 失败处理

三方不一致强制人工队列；机械轨命中未落入任何宣称（Parser 漏抽）→ 孤儿策略强制 GREY（未覆盖 ≠ 通过）

## 安全边界

**机器只能升级风险，不得自行放行高风险项**；PASS 不进人工队列（分级自动化的意义），
BLOCK 落在高风险行业/类目才强制法务终审

## 复用价值

★★★ 通用多源交叉验证模式：风控多模型投票、医学二意见、代码评审双人互查均可套用本仲裁协议

## 与协同流程的关系

CrossValidator Worker 只标记分歧不改判；GREY 项触发 Leader 升级法务（Element 终审）。
冲突记录本身进入证据包——"分歧即证据"
