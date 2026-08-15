---
name: claim-extract
description: 素材解析 Skill：把图片/视频/文案类营销素材抽取为结构化宣称清单（claims.json），是审查流水线的唯一入口。需要处理多模态素材或把非结构化内容变成可审查对象时使用。
---

# claim-extract · 素材解析

## 用途

把推文、电商详情页、直播口播稿、落地页、包装文案等素材，抽取为统一的**宣称清单**（claim list）——
功效/数据/荣誉/绝对化/比较五类宣称，逐条带原文引用与置信度。后续所有审查轨都以 claims 为输入。

## 输入 / 输出

- 输入：素材 URI（MinIO 路径）＋ 行业标签（用于路由行业规则包）
- 输出：`claims.json`（schema 见 `contracts/claims.schema.json`）：
  `claims: [{id, quote, claim_type, confidence}]`，quote 由管线负责定位到 span，杜绝手抄偏移

## 调用条件

- 流水线入口必经；素材上传后由 Leader 派发给 Parser Worker 执行
- 复赛接入 qwen3.5-vl-plus 做图片 OCR 与视频抽帧；初赛以样例输出代替 LLM 解析

## 依赖工具

qwen-vl（多模态）、ffmpeg（抽帧）、PyMuPDF（PDF）；可组合阿里云官方 OCR / OSS Skills

## 失败处理

- 置信度 < 0.8 的宣称标记 `unparsed`，**进入未覆盖清单而非默认放行**（未覆盖 ≠ 通过）
- OCR 失败重试 2 次退避后，素材整体转人工并写入批次 coverage 缺口

## 安全边界

素材原文不出内网；解析阶段对手机号/身份证正则脱敏、人脸打码后才进入 RAG 与日志

## 复用价值

★★★ 任何"非结构化内容 → 可审查对象"的场景（内容审核、招投标文件解析、病历质控抽项）均可直接复用

## 与协同流程的关系

Parser Worker 执行本 Skill → claims.json 写入任务 MinIO workspace → 房间 timeline 仅 @下游 +
文件路径；General / Industry / CrossValidator 依 claims 编号协同，避免大 JSON 刷屏
