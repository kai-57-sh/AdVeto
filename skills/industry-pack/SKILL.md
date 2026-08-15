---
name: industry-pack
description: 行业宣称规则包 Skill（插件轨）：医药/食品/金融等行业规则包以统一契约叠加在通用审查之上，换包即换行业，审查骨架零改动。需要让同一套流水线覆盖不同行业的专项法规时使用。
---

# industry-pack · 行业规则包

## 用途

把行业专项法规（《药品管理法》《医疗广告管理办法》、金融营销宣传规范、食品安全法……）抽象为
**声明式规则包**，叠加在通用审查之上。规则包 = 行业差异的全部：管线、证据链、审批流零改动。

## 输入 / 输出

- 输入：素材全文 ＋ industry 路由（food_health → food 包；finance → finance 包；medical_device → pharma 包）
- 输出：与词库轨同构的增量 hits（`{term, category, severity, law_ref, span, pack}`），在 cross-verify 处合并去重

## 调用条件

- 行业 ≠ 通用时由 IndustrySpecialist Worker 串接执行；规则包文件见 `packs/*.json`
- 已实现三包：`pharma`（械/药/医疗）、`food`（食品/保健食品）、`finance`（金融/投资/保险）；
  预留：教育（24 条）、房产（26 条）、酒类（23 条）

## 依赖工具

复用 forbidden-scan 的 AC 匹配底层（`match_patterns`）——单一实现，规则包只是数据

## 失败处理

- 未知行业：跳过本轨并告警，不阻断流水线（通用轨结果仍有效）
- 规则包 JSON 校验失败：拒绝加载并回退上版

## 安全边界

规则包**只增不删基线**（不能豁免通用词库的 block 命中）；包本身经审批版本化，随 Nacos Registry 发布/回滚

## 复用价值

★★★ 插件契约即复用卖点：第三方可按契约贡献新行业包（PR 进仓库），这是"跨行业可复制"
从 PPT 论证变成架构事实的载体；医疗包复用团队 TriNav 医学知识资产

## 与协同流程的关系

IndustrySpecialist 与 GeneralCompliance 并行、分目录写结论互不可见（防锚定偏差），
cross-verify 取齐后互证——行业轨是三轨证据之一
