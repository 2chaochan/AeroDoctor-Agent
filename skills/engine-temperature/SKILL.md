---
name: engine-temperature
description: 在 AeroDoctor 诊断任务涉及发动机温度分析时，组织传感器证据、手册检索与历史案例匹配。
---

# 发动机温度分析

状态：接口草案。对应工具与 Skill 加载器尚未实现，当前不能执行诊断。

## 输入

- 用户故障描述、适用机型与发动机信息。
- 温度相关字段、时间戳、单位及可获得的运行工况。
- 已有检查结果与历史维修线索。

## 预期流程

1. 检查输入字段、单位、时间范围和缺失情况；不足时输出缺失信息。
2. 通过 `tools/sensor_query.py` 查询观测，通过 `tools/anomaly_analysis.py` 提取异常证据。
3. 通过 `tools/manual_retrieval.py` 与 `tools/case_retrieval.py` 检索资料及相似案例。
4. 区分已观测事实与候选原因，给出下一步检查需求，并交给校验 Agent。

## 输出约定

返回异常证据、候选原因及各自依据、资料来源、待确认事项和建议检查项。
不得编造阈值、机型适用性、工具结果或复检结果。缺少适用资料时明确标记证据不足。
复检反馈由 `tools/state_comparison.py` 提供；本 Skill 不直接执行实际维修操作。
