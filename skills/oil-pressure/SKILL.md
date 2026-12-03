---
name: oil-pressure
description: 在 AeroDoctor 诊断任务涉及滑油压力分析时，组织传感器证据、手册检索与历史案例匹配。
---

# 滑油压力分析

状态：已启用，场景 `oil_pressure`，分析 Profile `relative_pressure_drop`。

## 输入

- 用户故障描述、适用机型与发动机信息。
- 当前案例的 E1 OilP、E1 OilT、E1 RPM、OAT、IAS，及已知单位、运行工况。
- 已有检查结果与历史维修线索。

## 证据与分析

1. 用 `query_sensor_data` 查询本任务通道，通过 `analyze_sensor_data` 分析返回的查询证据 ID。
2. 指标为合格样本后 1/3 与前 1/3 的滑油压力均值之差；负值表示下降。具体筛选、样本数和分析阈值由 `analysis_profile` 给出。
3. 用 `search_manual` 检索润滑系统、滑油压力指示与压力调节原理；用 `search_fault_cases` 查相似工单，保留来源。查询可用 oil pressure、lubrication、pressure indication 等英语术语。
4. 区分已观测事实与候选原因，给出下一步检查需求，并交给校验 Agent。

## 输出约定

按统一 JSON 返回 summary、hypotheses、pending_checks、evidence_ids，假设为 unconfirmed。
结合转速、油温及工况解释压力趋势，不由单一压力变化直接确认泵故障或泄漏。
若用户补充检查或复检反馈，依据新证据更新假设；需要重查时解释新矛盾。
不得编造阈值、机型适用性、工具结果或复检结果。缺少适用资料时明确标记证据不足。
当前公开 2days 子集没有相应油压故障标签；有压力通道只代表可分析，不代表已验证真实故障。
模拟压力下降及复检曲线明确标记为模拟。真实记录无可信配对或已审核单位时，不声称维修有效。
复检反馈由 `tools/state_comparison.py` 提供；本 Skill 不直接执行实际维修操作。
