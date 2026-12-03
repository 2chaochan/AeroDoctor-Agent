# AeroDoctor · agent-harness

基于 learn-claude-code 的轻量航空发动机辅助排障 Harness。已启用**滑油温度、滑油压力、发动机转速**三个 Skill，共用证据收集 → 候选原因 → 校验 → 人工反馈与恢复 → 复检比较 → 人工确认的流程。

## 快速运行

当前机器已经配置好项目 `.venv`、本地 Ollama 和模型。请在工程根目录执行：

```powershell
.\run.ps1
.\.venv\Scripts\python.exe -X utf8 -m evaluation.live_check --persistent
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
```

不带参数启动会进入持续交互终端，看到 `你 >` 后直接输入 Prompt。默认使用真实本地 **Qwen3.5-9B Q4_K_M + BGE-M3 + FAISS**。不再自动运行 demo，也不自动填写检查反馈、选择维修后记录或确认关闭。

`demo` 仍可通过 `.\run.ps1 demo` 显式运行，用于预设模拟闭环测试。模拟曲线和反馈均明确标记，检索资料来自真实 FAA 与 MaintNet，模拟闭环不是一次真实维修验证。

`run.ps1` 设置当前进程的本地模型路径，必要时启动工作区里的 Ollama 服务，并使用已有 GGUF 创建模型；不会重新下载模型。直接运行 Python 时也可使用已启动的本地服务。只有明确指定 `--backend replay` 才使用脚本模型；只有明确设置 `AERODOCTOR_RETRIEVAL=lexical` 才使用词法基线，生产默认不降级。

如需重建向量索引：`.\.venv\Scripts\python.exe -X utf8 app.py prepare --vectors`。来源及模型配置相同的索引会直接复用。首次建库较慢，正常查询只编码 Query。

预期状态：WAITING_FEEDBACK → WAITING_FEEDBACK → REVIEW_PENDING → CLOSED。分别等待专业检查反馈、处置报告与复检数据、最终人工确认。

## 持续交互终端

例如，你可以依次输入下面这些话。每一步由你决定何时继续，不是自动执行的脚本：

```text
你 > 帮我分析发动机滑油温度异常
系统会先列出案例并询问用哪份数据。
你 > 先用模拟数据
系统调用工具、检索资料，返回候选原因、证据和待核实事项。
你 > 为什么提出这个原因？请说明依据。
你 > 专业人员已经确认温度测量装置正常，请继续排查
你 > 我已完成处置，使用 SIM-OIL-AFTER 进行复检
你 > 确认关闭本次任务
```

同一终端保留当前任务与近期对话。普通问句用于解释报告，不会自动记成已完成的检查。没有指定数据时先询问案例；复检需要你明确提供已注册记录；关闭任务必须由你明确确认。终端由 Qwen 根据 Skill 目录选择分析主题，主题不明确时先澄清。

三个 Skill 均可直接用自然语言启动：

| Skill | 示例 Prompt | 配套模拟案例 | 工具提供的探索性指标 |
| --- | --- | --- | --- |
| engine-temperature | 用模拟数据分析发动机滑油温度异常 | SIM-OIL | 油温后段均值减前段均值 |
| oil-pressure | 用模拟滑油压力数据分析油压持续下降 | SIM-PRESSURE | 油压后段均值减前段均值 |
| engine-speed | 用模拟转速数据排查发动机转速波动 | SIM-RPM | RPM 总体标准差除以均值绝对值 |

指标、通道、工况筛选和分析阈值由 `config/*.json` 注册；统计指标不映射成固定故障结论。主控使用任务的 skill_id 加载专业说明，三个主题没有各自独立的 Agent Loop 或状态机。当前一次任务选择一个主分析主题，可用 /new 切换主题；已保存任务恢复时使用原来的场景配置。

每组模拟案例都有 BEFORE、AFTER、PERSIST 记录。AFTER 是预设较稳定的模拟记录，PERSIST 用于验证异常仍在时回到诊断，不能用于宣称真实维修有效。

常用辅助命令：`/cases` 查看案例，`/status` 查看当前状态，`/evidence E0002` 查看原始证据，`/resume T-...` 恢复指定任务，`/todos` 查看计划，`/memory` 查看工作记忆，`/new` 新任务，`/exit` 保存退出。退出不会自动关闭任务，下次启动会恢复上次终端会话。

也可直接执行 `.\.venv\Scripts\python.exe -X utf8 app.py chat`（需 Ollama 已运行）；不带 app.py 子命令同样进入终端。

## 兼容原有分步命令

将 TASK_ID 替换为 start 返回的任务 ID：

```powershell
.\run.ps1 start --case SIM-OIL --message "请分析发动机滑油温度异常"
.\run.ps1 feedback TASK_ID --text "模拟：测量装置正常" --measurement-normal --simulated
.\run.ps1 assess TASK_ID --after SIM-OIL-AFTER --disposition "模拟：专业人员完成检查及处置" --simulated
.\run.ps1 confirm TASK_ID --note "人工确认模拟回放结果"
.\run.ps1 status TASK_ID
```

反馈命令默认沿用任务 backend，支持跨进程恢复。runtime/tasks 保存状态及累计证据，runtime/traces 保存角色、工具参数、结果状态和耗时。SIM-OIL-PERSIST 用于验证异常仍存在时回到诊断；无可靠配对、单位或可比工况时进入 INCONCLUSIVE。

## 真实模型接口

实现使用 [Ollama 原生 /api/chat](https://docs.ollama.com/api/chat) 和 [tool calling](https://docs.ollama.com/capabilities/tool-calling)，无需 Anthropic Key。Ollama 已安装在 `runtime/ollama`，模型库在 `models/ollama`，本地模型名称为 `aerodoctor-qwen`。

需要手动调用或设置其他已配置模型时，可使用 `AERODOCTOR_MODEL` 指定名称，并执行：

```powershell
.\.venv\Scripts\python.exe -X utf8 app.py demo --backend ollama
```

默认模型 `aerodoctor-qwen`，服务地址可通过 OLLAMA_HOST 设置，默认 http://localhost:11434。本地导入文件为 `config/Modelfile`；文本排障不需要视觉投影。Qwen 使用 GPU，BGE-M3 使用 CPU。

调用失败会保存 FAILED_SAFE，不自动改用脚本。实际工具调用、诊断/主控/校验三个角色及完整模拟闭环已使用真实 Qwen 进行集成实测。实测报告见 `evaluation/acceptance.json`，任务快照及模型原始响应日志在报告标明的 runtime 路径中。之前的脚本回放报告可在 Git 历史中查看。

## 真实数据与检索

```powershell
.\.venv\Scripts\python.exe -X utf8 app.py prepare --real --vectors
.\run.ps1 start --case NGAFID-15242 --message "请分析发动机滑油温度异常"
```

--real 从固定的本地 NGAFID 数组 pickle 提取航班 15242，包含 8,622 个采样点、23 个原始通道，导出当前场景需要的五个通道。使用限定 NumPy 数组类型的 Unpickler，不接受任意上传 pickle。

- 本地头表 11,446 条，其中滑油冷却器维修标签 139 条，以本地发行版统计为准。
- 标签仅保存在评测文件，诊断无读取工具。MaintNet 不与当前航班自动联表。
- 无可验证维修配对键，真实航班仅进入 PARTIAL_DATA，原生单位尚未审核。
- 已提取航班未检出当前相对升温模式；维修标签不代表传感器一定呈现可检出的异常。
- Profile 使用首尾三分之一均值差及简单工况筛选，属于探索性统计，不是机型运行限制。
- 默认检索为 **BGE-M3 + FAISS**：本地权重、CLS pooling、L2 归一化、1024 维向量，归一化内积对应余弦相似度；不依赖外部推理服务。
- FAA 第 1、2、6、10 章共 816 个片段，保留原始页码、章节及偏移。MaintNet 6,169 条记录按问题向量化，返回相似问题与对应处置原文。
- 两份向量索引保存在 data/vector_store，各有来源/索引 SHA-256 和编码配置清单；缺失、损坏或过期会要求重建，不会静默改用词法检索。
- BGE-M3 从 models/bge-m3 离线加载，当前已实际编码并完成跨语言查询验证。
- 单元测试使用显式词法或小型向量替身以保持快速，真实 Qwen/BGE 由独立 live_check 端到端验收；两类结果分开记录。

## 当前 Harness 机制

### Hooks

统一记录 UserPromptSubmit、Start、PreToolUse、PostToolUse、ToolError、Stop、Error、LoopEnd、PreCompact、PostCompact。PreToolUse 可返回拒绝决策，Stop 可要求继续一轮（仍受轮次上限约束）。任务在工具调用后及最终报告接受时保存；异常与循环结束写入追踪。钩子是 Python 回调，不执行任意外部 shell 脚本。

### Permissions

角色白名单在工具执行入口强制检查，参数通过 schema 校验；隐藏工具不代表放弃执行检查。主控负责路由、人工反馈、待办和工作记忆；诊断角色负责领域数据和证据读取；校验角色没有工具权限。已有案例隔离、证据 ID 检查和最终人工确认继续有效。当前没有设备控制或外部修改工具，因此没有增加一套无人使用的审批平台。

### TodoWrite

主控可调用 todo_write/todo_read，最多 20 项、同时最多 1 项 in_progress。仅在显式计划有帮助时使用，不要求每次调查都建表或固定频率更新。pending/in_progress/completed 记录智能体工作进度，不证明专业人员完成了实物检查。计划与任务一起保存、恢复，终端用 `/todos` 查看。

### Memory

主控可用 memory_write/memory_read 保存和分页读取带证据引用的工作笔记；每任务最多 20 条。恢复同一任务时会注入近期笔记，终端用 `/memory` 查看。笔记标记为 unverified_working_note，N 编号不能充当 E 编号证据。当前实现的是**跨进程、同任务的工作记忆**，没有自动把未确认诊断写成跨飞机的长期经验库；长期记忆的审核、过期和纠错机制暂不扩展。

### Context compact

每次 Agent Loop 模型调用前估算消息与工具 schema 的输入开销；超过 6144 的近似 token 预算时，先把原始消息与工具结果归档到 runtime/context/任务ID，再缩短长文本，必要时移除完整的中间交互轮次。保留系统说明、当前任务请求、结果 envelope、证据编号、近期交互和任务快照。原始证据仍在任务文件，可用 read_evidence 分页读取；read_context 可按归档引用分页恢复工具结果或历史消息。最新分页读取不会立刻再次压成摘要。

预算是字符估算，不是 Qwen tokenizer 的精确计数；初始请求本身超预算时明确报错。当前没有额外模型总结调用或手动 compact 工具。终端意图路由和普通报告解释仍使用各自受限的近期历史，不宣称任意长会话都能无限保真。

本轮验证见 `evaluation/harness_acceptance.json`：69 项测试通过；真实本地 Qwen + BGE-M3/FAISS 完成带待办、工作记忆、跨进程恢复的模拟闭环。成功的实测任务未触发压缩，压缩与分页读回由针对性测试验证。联调中两次工具选择失败及通用接口修复也记录在报告中。

以上约束控制工具权限、参数、引用、存储和资源预算。故障假设、专业检查选择和回答措辞仍由模型结合 Skill 与证据生成，未恢复具体句式黑名单。

## learn-claude-code 来源与适配

上游 shareAI-lab/learn-claude-code，固定 commit 448c75bb596917ad196cc1fb7558f459c5c50fdd。

| 上游机制 | 本工程 |
| --- | --- |
| s01/s02 模型—工具—结果循环与 handler 分发 | harness/agent_loop.py、tool_registry.py，适配 Ollama 消息 |
| s03/s04 权限与生命周期事件 | 角色白名单、参数检查、Pre/PostToolUse 与追踪 |
| s06 独立上下文子智能体 | subagent.py；同一客户端，诊断与校验各有独立消息 |
| s07 SkillLoader | 从上游类直接适配，保留目录发现、frontmatter、按需加载 |
| s05 TodoWrite | 主控按需维护任务计划，随任务快照持久化 |
| s08 上下文压缩 | 超预算先归档，再压缩工具结果及完整历史轮次，支持按需读回 |
| s09 Memory | 借鉴持久化及按需读取；当前限定为任务内工作记忆，未照搬跨任务学习 |
| s15 集成思想 | 小型业务状态机连接上述机制，未复制完整课程运行时 |

完整上游保留在 references/learn-claude-code，适配代码的 MIT 声明在 harness/UPSTREAM_LICENSE。航空工具、业务状态机、角色 Prompt、回放器和测试为新增代码。未引入其他 Agent 平台、团队调度或额外服务框架。

## 目录与当前范围

harness 是执行核心；agents 仅定义角色及校验；tools 是领域函数；rag 提供文本索引和检索；evaluation 提供数据准备及脚本模型替身；tests 验证闭环、恢复、证据、权限和故障边界。

data/raw 保留原始资源，processed 保存可重建索引、CSV 和隔离评测标签。模型、安装包、参考仓库、大文件与 runtime 不进入 Git。

三个 Skill 均已接入工具、向量 RAG、本地 Qwen 和复检流程。压力下降和转速波动的闭环实测分别记录在 `evaluation/oil_pressure_acceptance.json`、`evaluation/engine_speed_acceptance.json`。

真实数据覆盖仍有限：本地 2days 子集的 `oil leak/pressure issue` 标签计数为 0，`engine idle/rpm issue` 为 162；有传感器字段并不代表有已验证的对应故障。现已提取的真实航班仍是 NGAFID-15242，没有可信前后配对、单位未审核，因此只能做部分数据分析，不能声称两个新 Skill 已完成真实维修验证。RPM 默认工况筛选偏向飞行中窗口，不覆盖怠速故障验证。

当前提供命令行入口、向量 RAG 和真实本地模型；未加入 Web UI、实际维修执行或上述范围外的其他场景。项目许可证待所有者选择，第三方资源遵循原始许可。

分别复测两个新 Skill：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evaluation.live_check --skill oil-pressure --persistent
.\.venv\Scripts\python.exe -X utf8 -m evaluation.live_check --skill engine-speed --persistent
```

模型原生工具调用若停在无效报告上，Harness 会使用同一模型的结构化工具选择接口，先由模型选择工具名称，再按照该工具 schema 生成参数。权限、参数、证据校验不变，工具顺序和候选原因仍由模型决定；不会用脚本结果替代模型输出。

## 环境重建

Python 3.11+。本次实际使用 Python 3.13，CPU PyTorch 2.15.0、Transformers 4.57.6、FAISS 1.16.0；其余约束见 requirements.txt。重新建立环境时，先从 PyTorch 官方 CPU wheel 源安装 torch，再安装 requirements.txt，可避免无意安装大型 CUDA 版 PyTorch。GPU 推理由 Ollama 自带库负责。

Ollama Windows 安装方式及本地 GGUF 导入分别参见 [官方 Windows 文档](https://docs.ollama.com/windows) 和 [模型导入文档](https://docs.ollama.com/import)。BGE 编码方式参照 [BAAI 模型卡](https://huggingface.co/BAAI/bge-m3) 及本地 Pooling/Normalize 配置。
