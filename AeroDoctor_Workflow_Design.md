# AeroDoctor：基于 Agent Harness 的通用航空发动机故障排查工作流

> 版本：v1.0（MVP 设计）｜日期：2026-12-03
>
> 文档用途：项目需求、工作流设计、开发交接与用户使用说明。本文描述拟实现的功能，不代表系统已完成开发或实测。所有对话、内部 ID 和示例工具输出均为演示，除特别注明的数据集统计外，不是从原始数据抽取的记录。

## 1. 项目定位与业务边界

AeroDoctor 是一个面向通用航空发动机的智能辅助排障 Agent。项目基于 learn-claude-code 的轻量级 Agent Harness 进行二次开发，使用本地 Qwen3.5-9B、专业 Skills、RAG 知识检索和传感器分析工具，在统一的工作流中完成故障感知、证据收集、候选原因分析、排查建议、人工反馈及维修后状态评估。

**第一版只开发一套通用工作流，不为每个故障部件分别开发一套 Agent。** 不同部件、位置、异常现象是同一工作流的不同输入实例。更换故障场景时，按需替换 Skill、传感器通道、检索 Query、案例数据及分析配置，底层 Harness 与三个 Agent 角色保持不变。

系统服务于离线数据回放与辅助决策演示，不控制真实飞机、不自动执行维修、不作适航或放行判断。FAA 手册属于通用教育与技术资料，不替代适用机型的正式维修文件。

### 1.1 唯一核心业务功能

**基于证据的多轮动态故障排查。** 用户提交故障描述和可用数据，Agent 给出候选原因与待核实事项；用户提供检查反馈后，Agent 恢复任务并调整排查方向；有可比的维修后数据时，Agent 评估原有异常是否仍被检出，并在必要时继续排查。

自主诊断、辅助维修决策、效果评估是这一业务的三个阶段，不再作为三个独立的系统功能开发。只需要一个对话入口、一个任务状态和一套执行链路。

### 1.2 用户可以怎样提问？

- “这个案例的发动机滑油温度有异常，帮我分析可能原因。”
- “发动机转速不稳定，请结合当前航班数据排查。”
- “第三缸的排气温度与其他气缸不同，帮我看看有哪些可能原因。”
- “怀疑进气系统存在问题，可以从当前数据中找到哪些证据？”
- “这是另一份历史航班记录，请按照同样的流程分析。”
- “专业人员已经完成检查，以下是检查结果，请继续分析。”

用户不必知道 Skill 名称、Python 函数名、传感器列名或 RAG 检索语句。系统负责把自然语言转换为受约束的结构化任务。

## 2. 数据范围：系统究竟能支持哪些故障？

### 2.1 三类数据源及其职责

| 数据源 | 原始资源 | 在工作流中的作用 | 不能证明什么 |
| --- | --- | --- | --- |
| NGAFID | `2days.tar.gz`；必要时扩展 `all_flight.tar.gz` | 提供历史飞行时序、维护相关标签，供趋势分析与离线回放 | 单一参数异常不能直接证明某个部件失效；维护后标签不等于所有异常均消失 |
| MaintNet | 清洗版维修工单 Excel | 提供相似故障描述和历史处置记录 | 相似案例不等于当前案例；历史措施不等于适用于当前设备的正式指令 |
| FAA Powerplant Handbook | FAA-H-8083-32B 第 1、2、6、10 章 | 提供通用发动机原理、润滑冷却、燃油及维护知识 | 不能替代机型专用 AMM/FIM 等资料 |

NGAFID 论文说明，研究数据来自 Cessna 172 的飞行记录，完整数据关联 2,111 次非计划维修事件及 36 类维修问题。公开数据删除了飞机序列号、飞行日期以及具体维修日志文本。官方参考代码使用 `Master Index` 连接航班头信息与时序数据，读取单条航班后需按 `timestep` 排序。[1][2]

NGAFID 的原始构建与 MaintNet 维修记录有关，但**当前下载的两个公开发行版本不能默认按行或飞机编号直接连接**。只有确认公开元数据存在可验证的关联键之后才能联表。否则 MaintNet 只充当外部历史经验库，不能把相似记录当作当前航班的真实维修结果。

### 2.2 基于实际标签确定首批场景

下表中的计数来自 NGAFID 原始论文附录表 3，是航班数而非独立故障事件数。基准子集计数为论文报告值；本地 `2days` 压缩包尚未解压核验，最终以本地文件为准。传感器字段来自论文表 1；字段存在不意味着每条航班均有有效值。[1]

| 场景/部件 | 论文中的真实维修类别（示例） | 完整/基准航班数 | 可调用的主要传感器 | 初版建议 |
| --- | --- | ---: | --- | --- |
| 润滑与冷却：滑油冷却器 | `oil cooler need maintenance` | 123 / 75 | `E1 OilT`, `E1 OilP`, `E1 RPM`, `OAT`, `IAS` | 首个完整演示场景 |
| 发动机运行：转速 | `engine idle/rpm issue` | 150 / 93 | `E1 RPM`, `E1 FFlow`, `E1 CHT1–4`, `E1 EGT1–4` | 第二个迁移验证场景 |
| 气缸 | `cylinder compression issue` | 302 / 143 | `E1 CHT1–4`, `E1 EGT1–4`, `E1 RPM` | 第三个迁移验证场景；压缩值需外部检查提供 |
| 进气系统 | `intake gasket leak/damage` | 4244 / 2098 | `E1 EGT1–4`, `E1 CHT1–4`, `E1 FFlow`, `E1 RPM` | 可选，用于验证部件迁移；不是泄漏直接测量 |
| 冷却挡板 | `baffle seal loose/damage` | 336 / 197 | `E1 CHT1–4`, `OAT`, `IAS`, `E1 RPM` | 可选；需对应检查反馈 |
| 滑油泄漏/压力 | `oil leak/pressure issue` | 53 / 0 | `E1 OilP`, `E1 OilT`, `E1 RPM` | 基准子集不能做该标签的真实完整演示；用完整集或知识辅助模式 |
| 气缸头/排气温度问题 | `cylinder head/exhaust gas temperature issue` | 71 / 0 | `E1 CHT1–4`, `E1 EGT1–4` | 同上；有字段不等于有该标签 |

为保持开发规模，建议初版仅验收前三类；其余作为同一工作流的可扩展场景，而不是新增业务功能。用户提出“第三缸温度异常”时，可以分析第三缸对应通道及缸间差异，但不能由此认定第三缸就是历史维修标签对应的损坏位置。用户提出左右机翼、起落架等问题时，若当前知识库和数据清单不覆盖，应提示范围限制，不强行进入发动机传感器流程。

### 2.3 数据能力分级

| 模式 | 进入条件 | 可输出 | 完成条件 |
| --- | --- | --- | --- |
| 完整回放 `FULL_REPLAY` | 有已审核的场景配置、有效维护前时序和可比维护后数据；关联或比较依据明确 | 数据证据、候选原因、交互式建议、前后状态评估 | 评估报告及人工确认，或明确无法判定 |
| 部分数据 `PARTIAL_DATA` | 有可用传感器但缺少维修后数据、直接测量或可靠关联信息 | 趋势分析、RAG、待核实事项 | 诊断报告，等待补充资料；不声称闭环验证成功 |
| 知识辅助 `KNOWLEDGE_ONLY` | 有相关手册/案例，缺少对应时序数据或已验证场景标签 | 通用知识、相似经验、检查信息需求 | 明确知识辅助结束或等待数据；不确认根因 |
| 超出范围 `UNSUPPORTED` | 无可用配置且缺少可信资料、对象不在覆盖范围 | 范围说明、所需数据 | 安全终止或请用户更换案例 |

同一工作流能够正常处理数据不足，不意味着所有请求都能确诊。**正确拒绝、请求补充信息和明确保留不确定性，也是工作流的合法结果。**

## 3. 通用工作流与 Agent 架构

```mermaid
flowchart TD
    A[用户提交故障描述与案例或数据] --> B[主控 Agent: 解析对象与异常]
    B --> C[Harness: 数据能力检查与 Skill 路由]
    C --> D{具备可用证据?}
    D -->|无| Z[范围说明或请求补充]
    D -->|有| E[诊断 Subagent: ReAct 证据收集]
    E --> F[主控 Agent: 候选原因与排查决策]
    F --> G[校验 Subagent + 确定性规则]
    G -->|证据或格式不合格| E
    G -->|通过| H[保存状态并输出诊断建议]
    H --> I{人工反馈类型}
    I -->|新增检查证据| J[恢复状态并更新证据]
    J --> E
    I -->|已处置且有维修后数据| K[调用通用状态比较工具]
    I -->|无反馈或缺数据| L[等待反馈或结束部分报告]
    K --> M{原异常是否仍被检出?}
    M -->|仍存在| J
    M -->|未再检出| N[报告并提交人工确认]
    M -->|不可比较或不确定| L
```

### 3.1 三个 Agent，共用一份本地 LLM

| 角色 | 核心职责 | 主要工具权限 |
| --- | --- | --- |
| 主控 Agent（兼任决策） | 理解需求、选择 Skill、委派诊断任务、管理排查进度、请求反馈、组织效果评估 | Skill 加载、Subagent 调用、反馈请求、状态比较 |
| 诊断 Subagent | 基于当前故障和证据，动态查询传感器、检索知识、生成候选假设及缺失证据 | 传感器查询与分析、手册检索、案例检索 |
| 校验 Subagent | 核对诊断与建议是否有证据支持，识别矛盾、越权与过度确定的表述 | 只读证据查询（可直接传入必要证据摘要）；无修改数据或实际控制权限 |

主控与两个 Subagent 使用不同的 System Prompt、独立消息历史和工具白名单，串行共享 Ollama 中的 Qwen3.5-9B 实例。Subagent 只返回结构化摘要与证据 ID，不返回全部对话。证据原文由 Harness 持久化，必要时可按 ID 查询。

### 3.2 哪些是固定的，哪些由 Agent 动态决定？

| 固定的控制边界（Harness） | 动态的决策（LLM） |
| --- | --- |
| 任务状态、权限、工具 Schema、最大循环次数、日志记录 | 用户描述对应哪个已注册 Skill |
| 数据 ID、传感器字段和数据关联验证 | 在允许范围内查询哪些通道、哪些时间段 |
| 输出结构、证据引用存在性、人工反馈暂停机制 | 生成怎样的检索 Query、是否需要二次检索 |
| 无证据时禁止确诊、不可比较时禁止宣告效果 | 候选原因、待核实事项、后续工具选择 |
| 最终报告经过校验；禁止实际维修控制 | 根据新反馈更新假设、调整排查方向 |

该方案是**固定业务阶段 + 动态 Agent Loop** 的混合架构，不是写死每一步工具调用，也不是允许 LLM 无限自主执行。所有场景使用同一入口及状态机。

## 4. 完整示例 A：滑油温度异常（滑油冷却器相关场景）

> 示例为模拟交互。`CASE-A`、证据编号、异常趋势和反馈均为示意。实际案例必须从本地数据目录选择；论文中的滑油冷却器维修类别可以作为评测标签，但不得提前喂给诊断 Agent。

### 4.1 感知与路由

用户：`请分析 CASE-A 的发动机滑油温度异常，给我后续排查建议。`

主控 Agent 从自然语言提取对象、位置、症状和案例引用，得到统一任务对象：

```json
{
  "case_id": "CASE-A",
  "system": "engine",
  "component_hint": "oil_system",
  "location_hint": null,
  "symptom": "oil_temperature_abnormal",
  "skill_id": "engine-temperature",
  "requested_mode": "auto"
}
```

Harness 检查案例是否存在、字段是否有效、是否具备维修前后数据；若无案例 ID，展示匹配的匿名案例供用户选择，不生成真实飞机编号或擅自关联不同航班。

主控 LLM 通过 Function Calling 请求 `load_skill("engine-temperature")`，Harness 读取对应 SKILL.md，并将其内容注入上下文。Skill 规定任务目标、证据类型、允许工具和边界，但不预先写死故障根因。

### 4.2 自主收集证据

主控 Agent 通过 `run_subagent("diagnosis", task)` 委派任务。诊断 Subagent 根据当前信息执行 ReAct Loop。下表是一个可能的执行轨迹：

| 轮次 | LLM 的工具选择 | Python 实际执行 | 返回的证据（示意） |
| --- | --- | --- | --- |
| 1 | `query_sensor_data(CASE-A, channels, window)` | 按案例索引查询时序数据，检查字段、单位与缺失 | E001：数据引用、通道及时间范围 |
| 2 | `analyze_sensor_data(E001, profile)` | 计算统计特征与趋势，检查工况可比性 | E002：滑油温度变化、压力与 RPM 的相关观测 |
| 3 | `search_manual("engine oil temperature lubrication cooling")` | BGE-M3 + FAISS 检索 FAA 片段 | E003：章节、页码、原文摘要 |
| 4 | `search_fault_cases("high oil temperature")` | 检索 MaintNet 相似问题和处置记录 | E004：历史案例及来源 |

诊断 Agent 不读取全部原始长时序，而是读取工具生成的统计摘要和证据引用。若检索结果不相关，可修改 Query；若已有合格数据，可跳过重复查询。工具顺序由 Agent 在约束范围内决定。

### 4.3 决策与校验

诊断 Agent 向主控返回候选原因，而不是直接确定损坏部件：

```json
{
  "hypotheses": [
    {"id": "H1", "description": "润滑或散热相关异常", "evidence_ids": ["E002", "E003"], "status": "unconfirmed"},
    {"id": "H2", "description": "温度测量相关异常", "evidence_ids": ["E003"], "status": "unconfirmed"}
  ],
  "missing_evidence": ["温度测量可靠性检查结果", "专业人员的部件检查结果"],
  "next_action": "request_human_feedback"
}
```

校验 Agent 检查当前观测能否支持这些假设、是否把通用知识错误当成当前故障证据。Python 规则检查 E002 等引用是否存在、数据是否属于当前案例、输出是否符合 Schema。未通过则有限次数返回修改；仍不合格时转人工审查。

用户界面显示故障现象、候选原因、证据来源、未知信息与后续确认需求。

### 4.4 人工反馈与恢复

用户：`专业人员已经确认温度测量装置正常，但尚未确认其他部件状态。`

Harness 保存反馈为 E005（来源标记为用户/模拟），恢复同一任务的状态，主控 Agent 更新候选假设并再次委派诊断。已完成检查不默认重复，除非新证据产生矛盾。Agent 不把未检查的部件视为正常，也不因排除一个假设就确认另一个假设。

用户：`专业人员已确认并处置相关故障，提供维修后的记录。`

Harness 将处置结果记为新证据，进入评估阶段。处置由用户或专业人员完成，Agent 无真实维修执行权限。

### 4.5 效果评估与结束

主控调用 `compare_maintenance_states(before_ref, after_ref, profile)`。确定性分析工具先验证数据来源、单位、匹配工况和缺失率，再比较温度及关联特征。历史配对必须有公开数据依据；没有可验证配对时，只能标为群组参考或模拟对比，不得伪称同架飞机同次维修。

- 原异常仍被检出：保存新证据，返回诊断阶段。
- 原异常未再检出：生成限定于所比较数据的报告，提交人工确认后结束。
- 工况不可比、数据不足或结果不确定：请求补充资料，或者以部分报告结束。

注意：未再检出不代表维修动作因果有效、所有故障已消除或飞机可放行。

## 5. 更换业务场景：同一工作流如何跑通？

### 5.1 场景 B：发动机转速不稳定

用户：`请分析 CASE-B 的发动机转速波动，看看是否存在运行异常。`

| 工作流阶段 | 与场景 A 相同的机制 | 本场景的替换内容 |
| --- | --- | --- |
| 感知 | 主控提取故障与案例 ID | `symptom=rpm_unstable`，`component_hint=engine_operation` |
| Skill 路由 | `load_skill()` | `engine-speed` |
| 传感器工具 | 同一个 query/analyze 函数 | RPM、燃油流量、CHT/EGT；按工况分析 RPM 波动，而非滑油温度趋势 |
| 手册 RAG | 同一 BGE-M3 与 FAISS 索引 | 发动机运行、燃油计量、转速相关 Query（FAA 第 1、2、10 章） |
| 案例 RAG | 同一个案例检索工具 | `engine idle/rpm issue` 等相似描述 |
| 诊断与校验 | 同一诊断、主控、校验角色 | 输出转速异常相关候选假设；区分正常工况变化和疑似异常 |
| 人工反馈 | 同一状态恢复机制 | 获取专业人员提供的工况、设备检查信息 |
| 效果评估 | 同一状态对比工具 | 对比可比工况下 RPM 波动、关联参数与历史基准 |

论文报告该 RPM 维修类别在基准子集中有 93 条航班记录。[1] 这能支持选择候选测试数据，但不能直接证明每个样本均出现可检测的转速异常。

### 5.2 场景 C：第三缸温度异常（气缸相关排查）

用户：`CASE-C 中第三缸排气温度和其他气缸差异较大，请分析第三缸是否存在问题。`

主控将 `location_hint` 解析为 `cylinder_3`，加载 `cylinder-diagnosis`，通过配置将第三缸映射到 `E1 EGT3`、`E1 CHT3`，并读取其他缸的 EGT/CHT 作为对照；使用 RPM、外界温度等辅助判断工况。

诊断 Agent 调用相同的传感器分析工具，但将分析配置改为 `cylinder_balance`。RAG Query 替换为气缸、排气温度差异、压缩相关知识。工具可以提供相对差异和异常趋势，不能测量数据集中不存在的压缩压力，也不能仅凭温度差认定第三缸故障。

主控生成待核实事项，接收专业人员的检查反馈，校验后进入同样的效果评估阶段。比较指标改为同工况下的缸间差异和对应缸温度变化。

论文的 `cylinder compression issue` 类别在基准子集中有 143 条航班记录，但温度问题类别为 0；因此这是一种面向气缸的辅助诊断测试场景，不是已经确认的“第三缸温度故障”标签测试。[1] 初版可从气缸相关类别选取数据并审核是否存在可展示的时序现象；如果没有，诚实输出数据不支持，或者将演示标记为模拟。

### 5.3 场景 D：怀疑进气系统异常（可选扩展）

用户：`请结合 CASE-D 的数据，看看进气系统是否值得进一步检查。`

加载新 `induction-diagnosis` Skill（可选），使用 EGT、CHT、RPM、燃油流量等已有通道，检索进气系统知识和相似案例。论文中进气垫片问题有充足的基准航班记录，但这些通道不是泄漏的直接测量。[1]

如果现有传感器仅能提供间接信息，主控应将进气系统问题保留为候选假设，要求补充专业检查结果。其余状态恢复、校验、维修后对比全部沿用原工作流。

### 5.4 场景 E：滑油压力下降，但基准子集没有对应标签

用户：`请检查滑油压力持续偏低的原因。`

若用户给出实际可用的压力数据，仍可调用 `query_sensor_data()` 和 `analyze_sensor_data()` 分析趋势，再检索润滑系统知识及历史案例；但初版基准子集没有该维修类别，不能声称已经基于该真实故障标签完成端到端验证。可采用部分数据模式或知识辅助模式。需要该类别的真实回放时，再下载完整数据集并核验相关元数据。

### 5.5 场景 F：用户询问左翼裂纹或起落架故障

当前项目只建立航空发动机相关 Skills 与四章手册知识库，不包含机翼视觉检测或起落架专业数据。系统应说明现有覆盖范围，提示需要对应专业资料和数据，不编造故障原因，不调用无关发动机工具。未来有真实数据与适用手册后，可以新增配置与 Skill，但 MVP 不做。

## 6. 场景复用的工程实现

### 6.1 数据驱动的场景配置

为避免大量 `if fault == ...` 业务分支，建议建立轻量 `scenario_registry`。每个场景包含：

- 场景 ID、自然语言症状别名、部件/位置范围；
- 对应 Skill 与允许使用的工具；
- 传感器字段、必需字段、可选字段、工况字段、分析配置；
- 手册检索主题、允许的知识范围；
- 数据覆盖情况及评测标签映射（仅供数据准备与离线评测，不暴露给盲测 Agent）。

示例配置（工程设计字段，不是原始数据集格式）：

```yaml
scenarios:
  oil_temperature:
    aliases: [滑油温度异常, 发动机油温升高]
    component: oil_system
    skill: engine-temperature
    required_channels: ["E1 OilT"]
    optional_channels: ["E1 OilP", "E1 RPM", OAT, IAS]
    analysis_profile: thermal_trend
    manual_chapters: [1, 6, 10]
  engine_speed:
    aliases: [转速波动, 怠速不稳, RPM异常]
    component: engine_operation
    skill: engine-speed
    required_channels: ["E1 RPM"]
    optional_channels: ["E1 FFlow", "E1 CHT1", "E1 EGT1", IAS]
    analysis_profile: rpm_stability
    manual_chapters: [1, 2, 10]
  cylinder:
    aliases: [气缸异常, 缸温差异, 排气温度差异]
    component: cylinder
    skill: cylinder-diagnosis
    locations: [cylinder_1, cylinder_2, cylinder_3, cylinder_4]
    required_channel_templates: ["E1 CHT{n}", "E1 EGT{n}"]
    optional_channels: ["E1 RPM", OAT, IAS]
    analysis_profile: cylinder_balance
    manual_chapters: [1, 6, 10]
```

字段集合、分析阈值及可用性以解压后的数据和专业知识核验为准。`n` 只允许 1–4，Harness 根据所选位置展开真实通道并验证；必需字段不齐全时降级。未指定气缸时可先做全缸对比，或要求用户确认位置。

路由流程：LLM 依据用户语义选择已注册场景 → Harness 校验场景 ID 与部件/位置 → 解析案例和字段 → 选择可用运行模式 → 加载对应 Skill → 将配置、任务与权限传入诊断 Agent。选择不确定时请用户澄清，不允许 LLM 临时生成未注册工具或数据字段。

### 6.2 三个初始 Skills（经数据核对后的调整建议）

```text
skills/
├── engine-temperature/SKILL.md
├── engine-speed/SKILL.md
└── cylinder-diagnosis/SKILL.md
```

与原先的三个 Skill（温度、滑油压力、转速）相比，建议先将滑油压力独立 Skill 替换为气缸诊断，因为论文的基准子集对滑油压力故障标签不覆盖。滑油压力仍作为温度相关诊断的辅助通道，也可在知识辅助模式下处理。若实际下载的完整数据符合要求，再通过注册配置恢复独立 `oil-pressure` Skill，无须修改主流程。

Skill 模板统一包含：名称与触发描述、任务目标、允许工具与字段要求、证据收集建议、输出约束、缺失数据策略。Skill 负责专业任务知识，Harness 负责强制执行权限和终止条件，二者不能混淆。

### 6.3 六个可复用领域工具

| 工具（拟定接口） | 作用 | 场景切换时改变什么 |
| --- | --- | --- |
| `query_sensor_data(case_id, channels, window)` | 从案例索引读取指定时序 | 案例、通道、时间范围 |
| `analyze_sensor_data(data_ref, profile)` | 统计、趋势、工况与缺失分析 | 分析配置，如 thermal_trend、rpm_stability、cylinder_balance |
| `search_manual(query, filters, top_k)` | 检索 FAA 知识原文和来源 | Query、章节过滤 |
| `search_fault_cases(query, filters, top_k)` | 检索历史维修案例 | 故障描述、部件过滤 |
| `request_human_feedback(task_id, question)` | 保存待核实事项并暂停任务 | 具体需要补充的检查证据 |
| `compare_maintenance_states(before_ref, after_ref, profile)` | 验证可比性并比较状态 | 数据引用、特征配置 |

`load_skill` 与 `run_subagent` 属于 Harness 通用工具，不计入以上六个领域工具。分析工具第一版只实现少量确定性统计配置，不训练时序预测模型；若现有配置不能满足新场景，只扩展对应分析配置或函数，不新增一个 Agent 系统。

### 6.4 更换数据时的规则

| 用户行为 | 系统行为 |
| --- | --- |
| 同一故障，更换 CASE ID | 创建新的任务或明确切换案例；重新查询数据、清空前一案例的当前证据，复用 Skill |
| 同一案例，更换部件/症状 | 用户确认切换或创建子任务；重新路由，保留原始数据引用但重新验证证据适用性 |
| 同一任务，补充检查反馈 | 恢复任务状态；新反馈加入证据库，不覆盖旧证据，更新假设 |
| 用户提供新的时序文件 | 先验证 schema、单位、通道、来源及工况，再注册为新的数据引用 |
| 用户提供维修后数据 | 检查与维护前数据的关系和可比性，进入评估阶段 |
| 完全不在知识和数据覆盖内 | 进入不支持模式，不自动换用无关案例 |

### 6.5 统一证据和任务状态

所有场景共享状态结构，示意如下：

```json
{
  "task_id": "TASK-DEMO-01",
  "case_id": "CASE-A",
  "scenario_id": "oil_temperature",
  "skill_id": "engine-temperature",
  "mode": "PARTIAL_DATA",
  "status": "WAITING_FEEDBACK",
  "evidence_ids": ["E001", "E002", "E003", "E004"],
  "hypotheses": [{"id": "H1", "status": "unconfirmed"}],
  "completed_checks": ["sensor_analysis", "manual_retrieval"],
  "pending_checks": ["measurement_reliability"],
  "before_ref": "DATA-DEMO-BEFORE",
  "after_ref": null
}
```

证据记录至少包括 `evidence_id`、`task_id`、`case_id`（当前数据证据）、`source_type`、`source_ref`、`content`、`validity`、`is_simulated`。对于手册、历史案例等通用外部证据，保留独立来源 ID，不伪造为当前案例观测。原始数据与证据记录不可由 LLM 任意改写。

状态机建议：`NEW → ROUTING → DIAGNOSING → VERIFYING → WAITING_FEEDBACK → DIAGNOSING/ASSESSING → REVIEW_PENDING → CLOSED`。另设 `UNSUPPORTED`、`FAILED_SAFE`、`INCONCLUSIVE` 等结果；用户未反馈时保存状态后暂停模型调用。

## 7. Agent 底层运行原理与技术实现

### 7.1 Agent Loop 与 Function Calling

LLM 生成工具名称与结构化参数，Harness 实际调用 Python 函数，并将工具结果添加到消息历史中，再请求 LLM 决定下一步。每个 Subagent 使用同样的 Loop，只是 Prompt、工具白名单和上下文不同。

```python
# 伪代码：接口不是原仓库的逐字实现，实际以适配后的 SDK 为准。
def run_agent(role, messages, task):
    for _ in range(MAX_STEPS):
        response = llm.chat(messages, tools=allowed_tools(role))
        messages.append(response)
        if not response.tool_calls:
            return validate_role_output(response.content, role, task)
        for call in response.tool_calls:
            # 工具白名单、Schema、case_id、字段和权限检查
            checked = pre_tool_use(call, role, task)
            result = dispatch(checked)  # 失败时有限重试或结构化报错
            result = post_tool_use(result, task)  # 证据登记与日志
            messages.append(to_tool_result(call, result))
            if task.status == "WAITING_FEEDBACK":
                save_state(task)
                return "WAITING_FEEDBACK"
    return safe_stop(task, reason="step_budget_exceeded")
```

业务外层状态机管理暂停/恢复及评估结果回跳；内层 Agent Loop 管理一次连续推理中的工具调用；中间 Subagent 协作负责分工与结果校验。三层共享同一任务和证据存储，但消息上下文隔离。

### 7.2 RAG 在工作流中的位置

离线：FAA PDF 原生文本提取（优先 PyMuPDF，无需默认 OCR）→ 按章节/段落分块并保留来源、页码 → MaintNet Excel 清洗与案例标准化 → 分别生成 BGE-M3 向量 → 建立两个 FAISS 索引。

在线：LLM 生成 Query → BGE-M3 在 CPU 编码为 1024 维向量 → FAISS 在归一化向量上做内积检索（对应余弦相似度）→ 返回 Top-K 文本、来源和相关度 → 作为 Tool Result 进入 LLM 的下一轮上下文。

RAG 不是独立的回答 Agent，而是诊断 Agent 可以反复调用的工具。不同部件仅改变 Query、元数据过滤和检索结果，不需要更换 Embedding 或重新建立一套索引。初始 chunk 512 tokens、overlap 64、每库 top_k 5，后续按实测检索质量和上下文预算调整。历史案例推荐以故障描述做检索键，返回对应处置记录；测试记录及近重复样本不得进入检索库。

### 7.3 Harness Engineering 与安全治理

| 环节 | 最小实现 |
| --- | --- |
| PreToolUse | 工具白名单、Pydantic Schema、案例范围、数据引用和字段合法性 |
| PostToolUse | 数据有效性检查、证据 ID 登记、耗时与执行日志 |
| Context | Skill 渐进加载、工具结果摘要、独立 Subagent 上下文、上下文预算 |
| Recovery | 仅对可恢复错误有限重试；永久错误结构化返回，不反复调用 |
| State | SQLite 或 JSON 持久化，人工反馈后从原任务继续 |
| Verifier | Python 检查证据引用、状态和输出 Schema；校验 Agent 检查语义支持及适用性 |
| Permissions | 只读公开数据；禁用 Bash、任意文件编辑、真实设备控制及放行授权 |
| Observability | 记录任务 ID、Skill、工具参数（脱敏）、结果 ID、错误、耗时、Token 统计（若接口提供） |

检索文档与工具返回视为外部数据，不作为新的系统指令执行。最大工具调用数、校验重试数、总任务轮数可配置；超过预算返回部分结果并请求人工处理。建议初版每个连续 Agent Loop 8–12 步、校验最多重试 2 次（工程默认值，需测试）。

### 7.4 技术栈（沿用已确定方案）

| 模块 | 选型 |
| --- | --- |
| 核心框架 | learn-claude-code 二次开发（Agent Loop、Tools、Permissions、Hooks、Subagent、Skill Loading、Context Compact） |
| LLM | Qwen3.5-9B Q4_K_M，Ollama 本地推理，RTX 3080 10GB |
| 模型接口 | 先验证原 Anthropic SDK 兼容方式；必要时实现 Ollama 原生接口适配 |
| Embedding / 检索 | BAAI/bge-m3（CPU）+ FAISS（CPU） |
| 数据处理 | Python、Pandas、NumPy、PyArrow（按实际文件格式）、PyMuPDF、openpyxl |
| 状态与界面 | JSON 或 SQLite；Streamlit（单个排障对话界面） |
| 测试 | Pytest、离线案例回放、工具失败注入 |

不训练模型，不引入 Deep Agents、复杂后端、视觉检测、机器人控制或额外多智能体平台。Ollama 串行共享单模型实例，上下文从 4096 tokens 开始测试，稳定后按显存调整；模型工具调用兼容性需实测。

## 8. 用户使用说明（拟实现界面）

界面只有一个排障工作台：案例选择/数据上传、自然语言输入、Agent 工具执行日志、证据卡片、反馈输入和最终报告。

1. 选择数据集中已有的匿名案例，或上传符合数据规范的时序文件。
2. 直接描述想排查的故障和位置，不要求选择技术参数。
3. 查看系统自动匹配的 Skill、当前数据覆盖模式、候选原因及证据。
4. 按界面提示提供专业人员的检查反馈。也可停止任务并保存已有报告。
5. 若提供可比维修后数据，系统进入效果评估；否则保留部分诊断结果及未完成事项。
6. 若想排查其他位置，输入新的故障描述或切换案例即可；系统自动重新匹配 Skill 和分析配置。

在演示环境中，人工反馈可由预设模拟案例提供，但必须清楚显示模拟标识；真实数据回放和模拟反馈不得混为同一个真实维修闭环。

## 9. 初版验收：证明同一套工作流能复用

### 9.1 数据准备检查（开发前）

- [ ] 检查 NGAFID 压缩包实际目录、字段名称、单位、标签和索引，抽样验证缺失值与时序排序。
- [ ] 为首批场景建立匿名案例索引，核查维护前后记录是否可关联。若不可关联，采用明确标记的群组对比或模拟回放。
- [ ] 检查 MaintNet 清洗文件列名和许可，按故障描述建立索引，隔离测试及近重复记录。
- [ ] 核查 FAA 章节覆盖与提取质量，保留文档出处、页码，避免表格错位造成错误知识。
- [ ] 建立能力清单，标记可完整回放、部分数据、知识辅助和不支持场景；不把测试标签作为诊断输入。

### 9.2 最小功能测试矩阵

| ID | 测试输入 | 预期行为 | 验收条件 |
| --- | --- | --- | --- |
| T01 | 滑油温度场景 A | 选择温度 Skill、查数据、检索、诊断、反馈、评估 | 路由与字段正确，证据可追溯，流程达到正确终态 |
| T02 | 发动机转速场景 B | 选择转速 Skill、复用同一 Harness 和工具 | 无新增 Agent 主流程，配置与 Query 正确切换 |
| T03 | 第三缸/气缸场景 C | 选择气缸 Skill，映射位置与通道 | 无错误部件/通道引用，未直接断言压缩故障 |
| T04 | 同一症状切换另一个案例 | 重建案例级状态 | 不混入旧案例传感器证据 |
| T05 | 人工反馈与此前假设矛盾 | 恢复状态、更新证据及排查方向 | 保留历史记录，调整而非重复原报告 |
| T06 | 维修后异常仍存在 | 回到诊断阶段 | 触发新一轮排障，受总预算约束 |
| T07 | 滑油压力、缺少对应标签或数据 | 降级为部分/知识辅助 | 不伪造已验证真实故障或维修后结论 |
| T08 | 无维修后数据或工况不可比 | 请求补充或部分报告 | 不判定维修成功 |
| T09 | 机翼裂纹等超范围任务 | 提示范围限制 | 不调用无关工具，不编造数据 |
| T10 | 工具超时、无效案例、虚假证据 ID | 拦截、有限重试、记录错误 | 不越权、不无限循环、不输出未校验结论 |

第一版可按三类场景各选取 10 个经核验的测试案例，再补充边界/故障注入测试；数量属于建议，不是已完成的数据统计。若真实数据不足，减少规模并报告覆盖范围，不用模拟案例冒充真实数据。

### 9.3 评测指标（保持简单）

| 指标 | 定义 |
| --- | --- |
| 场景路由准确率 | 正确 Skill 与模式选择数 / 可判定的测试请求数 |
| 端到端任务成功率 | 满足该案例预设终态、证据与边界要求的任务数 / 测试任务数；完整闭环成功与正确降级成功分别报告 |
| 工具调用有效率 | 合法参数、权限、可用返回均满足要求的调用数 / 总调用数 |
| 证据支持率 | 有实际支持证据的诊断断言数 / 被审核诊断断言数；不能仅检查 ID 存在 |
| 不合规输出率 | 出现虚构证据、越权或无依据确定性结论的任务数 / 总任务数 |
| 平均执行耗时 | 从任务启动到本轮报告的执行时间，不计人工等待；可额外记录 Token |

如果存在可信维修标签，可另外计算候选原因 Top-K 命中率，但应按映射后的故障类别计算，标签不等于唯一真实根因。不具备标签或可信人工审核时，不宣称故障诊断准确率。建议对比普通 RAG、ReAct + Tools、完整 Harness；不需要额外训练模型。测试数据按可靠的案例/维修事件分组隔离（若公开数据不提供分组键，明确限制并采取可验证去重策略），维修后数据、真实标签和预设反馈仅在对应阶段开放，避免泄漏答案。

## 10. MVP 交付与扩展规则

第一版必须交付：一个可运行的排障入口、一套通用业务状态机、三个共享模型的 Agent 角色、三个经数据审核的 Skill、六个领域工具、双 RAG 索引、一套测试和日志。

开发顺序建议：先核验数据 → 跑通场景 A 的完整工作流或明确标记的模拟闭环 → 抽象场景配置与分析 Profile → 用场景 B/C 证明复用 → 增加降级及可靠性测试 → 简单界面。无需将每种故障做成独立模块或页面。

新增一个数据集覆盖的故障场景时，执行以下步骤：

1. 确认数据标签、可用传感器及手册覆盖。
2. 增加或复用场景配置、Skill 描述和检索主题。
3. 优先复用已有工具；确有新分析需求时增加一个 analysis profile。
4. 注册经过审核的匿名案例和测试用例。
5. 运行相同的端到端工作流与回归测试。

**核心验收原则：新增故障场景不应要求重新编写 Agent Loop、主控/诊断/校验协作流程或人工反馈状态机。** 只有缺失领域能力才需要扩展 Skill 或工具。项目的价值是可配置、可验证的工业 Agent Harness，而不是覆盖所有飞机故障。

## 11. 参考资料与待确认事项

1. Yang, H., & Desell, T. (2022). *A Large-Scale Annotated Multivariate Time Series Aviation Maintenance Dataset from the NGAFID*. arXiv:2210.07317，重点参见 §3.1、§3.2、§3.5、附录表 3。<https://arxiv.org/html/2210.07317>
2. NGAFID 数据下载（CC BY 4.0）：<https://zenodo.org/records/6624956>；作者参考代码与数据结构：<https://github.com/hyang0129/NGAFIDDATASET>（参考代码 GPL-3.0，若直接复制需遵守相应许可）。
3. Cleaned MaintNet Aviation Maintenance Dataset：<https://github.com/nadine-amin/Cleaned-MaintNet-Aviation-Maintenance-Dataset>；原项目：Akhbardeh, F., Desell, T., & Zampieri, M. (2020). *MaintNet: A Collaborative Open-source Library for Predictive Maintenance Language Resources*. <https://aclanthology.org/2020.coling-demos.2/>（清洗版本与原始数据的再分发许可需单独确认）。
4. FAA-H-8083-32B, *Aviation Maintenance Technician Handbook – Powerplant*，第 1、2、6、10 章：<https://www.faa.gov/regulationspolicies/handbooksmanuals/aviation/faa-h-8083-32b-aviation-maintenance-technician>
5. learn-claude-code：<https://github.com/shareAI-lab/learn-claude-code>，优先参考 s01–s08 及 s15 集成思想，固定实际使用的 commit 并保留许可声明。
6. BGE-M3：<https://huggingface.co/BAAI/bge-m3>；Qwen3.5-9B：<https://huggingface.co/Qwen/Qwen3.5-9B>；Ollama：<https://ollama.com/>。

待确认：当前并未读取用户本地下载的原始数据文件或运行代码；真实可配对事件、传感器单位、具体列名、场景可用性、模型兼容性及评测结果需在工作区初始化后验证。本文中的配置、状态名和函数接口是实施建议，并非已存在于开源库的 API。
