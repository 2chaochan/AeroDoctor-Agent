# AeroDoctor · agent-harness

基于 learn-claude-code 的轻量航空发动机辅助排障 Harness。当前仅启用**滑油温度异常**：证据收集 → 候选原因 → 校验 → 人工反馈与恢复 → 复检比较 → 人工确认。

## 快速运行

Python 3.11+，在工程根目录执行：

```powershell
python -m pip install -r requirements.txt
python -X utf8 app.py prepare
python -X utf8 app.py demo
python -X utf8 -m pytest -q
```

demo 默认 backend 为 replay：模型响应为显式脚本替身，传感器为合成曲线；资料检索使用真实 FAA 与 MaintNet。这是可重复的 Harness 验收，不是 Qwen 推理评测或真实维修。

预期状态：WAITING_FEEDBACK → WAITING_FEEDBACK → REVIEW_PENDING → CLOSED。分别等待专业检查反馈、处置报告与复检数据、最终人工确认。

## 分步交互

将 TASK_ID 替换为 start 返回的任务 ID：

```powershell
python -X utf8 app.py start --case SIM-OIL --message "请分析发动机滑油温度异常" --backend replay
python -X utf8 app.py feedback TASK_ID --text "模拟：测量装置正常" --measurement-normal --simulated
python -X utf8 app.py assess TASK_ID --after SIM-OIL-AFTER --disposition "模拟：专业人员完成检查及处置" --simulated
python -X utf8 app.py confirm TASK_ID --note "人工确认模拟回放结果"
python -X utf8 app.py status TASK_ID
```

反馈命令默认沿用任务 backend，支持跨进程恢复。runtime/tasks 保存状态及累计证据，runtime/traces 保存角色、工具参数、结果状态和耗时。SIM-OIL-PERSIST 用于验证异常仍存在时回到诊断；无可靠配对、单位或可比工况时进入 INCONCLUSIVE。

## 真实模型接口

实现使用 [Ollama 原生 /api/chat](https://docs.ollama.com/api/chat) 和 [tool calling](https://docs.ollama.com/capabilities/tool-calling)，无需 Anthropic Key。本机尚无已启动的 Ollama 服务。

启动服务并准备支持工具调用的本地模型后，将 AERODOCTOR_MODEL 设置为模型名称，执行：

```powershell
python -X utf8 app.py demo --backend ollama
```

默认模型 qwen3.5:9b，服务地址可通过 OLLAMA_HOST 设置，默认 http://localhost:11434。已下载 GGUF 可按 Ollama 的本地模型导入流程使用；文本排障不需要视觉投影。

调用失败会保存 FAILED_SAFE，不自动改用脚本伪装模型成功。HTTP 协议已用本地测试服务验证，真实 Qwen 的工具调用与语义校验仍需服务启动后实测。

## 真实数据与检索

```powershell
python -X utf8 app.py prepare --real
python -X utf8 app.py start --case NGAFID-15242 --message "请分析发动机滑油温度异常" --backend replay
```

--real 从固定的本地 NGAFID 数组 pickle 提取航班 15242，包含 8,622 个采样点、23 个原始通道，导出当前场景需要的五个通道。使用限定 NumPy 数组类型的 Unpickler，不接受任意上传 pickle。

- 本地头表 11,446 条，其中滑油冷却器维修标签 139 条，以本地发行版统计为准。
- 标签仅保存在评测文件，诊断无读取工具。MaintNet 不与当前航班自动联表。
- 无可验证维修配对键，真实航班仅进入 PARTIAL_DATA，原生单位尚未审核。
- 已提取航班未检出当前相对升温模式；维修标签不代表传感器一定呈现可检出的异常。
- Profile 使用首尾三分之一均值差及简单工况筛选，属于探索性统计，不是机型运行限制。
- 当前检索为**词法 TF-IDF 基线**，非 BGE-M3/FAISS。FAA 索引第 1、2、6、10 章并排除目录页，保留来源、页码及偏移。MaintNet 按问题检索并返回处置原文。
- 已下载 BGE-M3 保留于 models/bge-m3，本轮未加载或验证语义向量检索。
- 真实数据工具分析与脚本模型回放分别标记，replay 不代表真实 LLM 推理。

## learn-claude-code 来源与适配

上游 shareAI-lab/learn-claude-code，固定 commit 448c75bb596917ad196cc1fb7558f459c5c50fdd。

| 上游机制 | 本工程 |
| --- | --- |
| s01/s02 模型—工具—结果循环与 handler 分发 | harness/agent_loop.py、tool_registry.py，适配 Ollama 消息 |
| s03/s04 权限与生命周期事件 | 角色白名单、参数检查、Pre/PostToolUse 与追踪 |
| s06 独立上下文子智能体 | subagent.py；同一客户端，诊断与校验各有独立消息 |
| s07 SkillLoader | 从上游类直接适配，保留目录发现、frontmatter、按需加载 |
| s08 上下文压缩 | 旧工具结果微压缩，原始证据保存在任务状态 |
| s15 集成思想 | 小型业务状态机连接上述机制，未复制完整课程运行时 |

完整上游保留在 references/learn-claude-code，适配代码的 MIT 声明在 harness/UPSTREAM_LICENSE。航空工具、业务状态机、角色 Prompt、回放器和测试为新增代码。未引入其他 Agent 平台、团队调度或额外服务框架。

## 目录与当前范围

harness 是执行核心；agents 仅定义角色及校验；tools 是领域函数；rag 提供文本索引和检索；evaluation 提供数据准备及脚本模型替身；tests 验证闭环、恢复、证据、权限和故障边界。

data/raw 保留原始资源，processed 保存可重建索引、CSV 和隔离评测标签。模型、安装包、参考仓库、大文件与 runtime 不进入 Git。

仅 engine-temperature Skill 已启用，其他两个 Skill 保留草案。本轮提供命令行入口，未加入 Web UI、向量 RAG、实际维修执行或其他故障场景。项目许可证待所有者选择，第三方资源遵循原始许可。
