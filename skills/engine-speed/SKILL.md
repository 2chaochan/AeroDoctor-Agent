---
name: engine-speed
description: 在 AeroDoctor 诊断任务涉及发动机转速分析时，组织传感器证据、手册检索与历史案例匹配。
---

# 发动机转速分析

状态：已启用，场景 `engine_speed`，分析 Profile `rpm_stability`。

## 输入

- 用户故障描述、适用机型与发动机信息。
- 当前案例的 E1 RPM、E1 OilT、E1 OilP、OAT、IAS，及已知单位与运行阶段。
- 已有检查结果与历史维修线索。

## 证据与分析

1. 用 `query_sensor_data` 查询本任务通道，通过 `analyze_sensor_data` 分析返回的查询证据 ID。
2. 转速变异系数为合格样本 RPM 总体标准差除以均值绝对值，无量纲；不是超转速判据。
3. 用 `search_manual` 检索发动机运行、供油、点火与转速相关原理；用 `search_fault_cases` 查相似问题，保留来源。查询可用 engine RPM、rough running、engine speed 等术语。
4. 区分已观测事实与候选原因，给出下一步检查需求，并交给校验 Agent。

## 输出约定

按统一 JSON 返回 summary、hypotheses、pending_checks、evidence_ids，假设为 unconfirmed。
先查看 Profile 的工况筛选和样本数。当前默认分析飞行中窗口，不能把该窗口指标当成怠速故障验证。
区分正常功率/阶段变化、测量问题与待核实系统因素；变异系数较高不直接证明发动机故障。
当前工具未查询燃油流量或气缸温度时，不能把这些参数写成已观测事实，可提出补充信息需求。
根据人工反馈更新假设，复检不稳定时继续排查；模拟数据不能作为真实故障准确率证据。
不得编造阈值、机型适用性、工具结果或复检结果。缺少适用资料时明确标记证据不足。
复检反馈由 `tools/state_comparison.py` 提供；本 Skill 不直接执行实际维修操作。
