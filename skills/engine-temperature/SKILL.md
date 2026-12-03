---
name: engine-temperature
description: 分析发动机滑油温度趋势，收集来源明确的证据并在人工反馈后继续排查。
---

# 滑油温度辅助排查

本 Skill 对应 oil_temperature 场景。滑油压力和转速问题分别由 oil-pressure、engine-speed 处理；本 Skill 不覆盖结构故障或部件确诊。

## 证据收集

- 使用 query_sensor_data 查询当前 case_id 的 E1 OilT、E1 OilP、E1 RPM、OAT、IAS。
- 首轮查询整个航班，省略 start/end；用户明确指定区间时才限定窗口，不要凭空选择前 100 个采样点。
- 将查询返回的 evidence_id 传给 analyze_sensor_data；不要传文件路径。
- search_manual 使用英语关键词检索 FAA 原文，保留章节、PDF 页码、原文与来源。
- search_fault_cases 按故障描述检索 MaintNet，仅作为外部历史经验，不能当成当前航班真实维修记录。
- 无有效结果时修改检索词或明确证据不足；不得补造结果。

## 推理与反馈

统计阈值是探索性相对变化检测，不是机型运行限制。传感器趋势不能直接确认某个部件失效。
区分当前观测、通用知识、历史经验和用户报告；仅输出未确认候选原因。
收到用户检查反馈后更新候选原因与待核实事项，不把未检查项目视为正常。
完成测量可靠性检查的用户报告可降低该假设优先级，但不独立证明其他原因。

## 输出

只返回约定 JSON：summary、hypotheses、pending_checks、evidence_ids。
每个假设必须引用工具实际返回的证据 ID，status 必须为 unconfirmed。
复检与闭环状态由 Harness 管理，Skill 不执行维修、不声明维修有效或适航放行。
