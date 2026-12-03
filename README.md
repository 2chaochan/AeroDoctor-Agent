# AeroDoctor：从零配置与运行

AeroDoctor 是基于 learn-claude-code 思路实现的轻量飞机发动机辅助排障智能体。当前支持滑油温度、滑油压力、发动机转速三个 Skill，使用本地 Qwen、BGE-M3 和 FAISS 完成证据收集、候选原因分析、人工反馈、复检比较与任务关闭。

本文以 **Windows + PowerShell** 为例。所有命令均在克隆后的仓库根目录执行。仓库只包含源码、配置、Skills、测试和验收记录；模型、数据、向量索引、虚拟环境和运行日志需要在本机准备。

## 1. 安装基础环境并克隆

- [Python Windows 下载](https://www.python.org/downloads/windows/)：Python 3.11 或更高版本，安装时启用 Python Launcher。项目已有环境实测使用 Python 3.13。
- [Git for Windows](https://git-scm.com/download/win)。
- [Ollama Windows 下载](https://ollama.com/download/windows)，也可在 [官方 Releases](https://github.com/ollama/ollama/releases) 下载 Windows 可移植 ZIP。

Qwen 使用 Ollama 推理，BGE-M3 当前在 CPU 上运行。原机器使用 RTX 3080 10 GB；这不是最低硬件要求。请为模型、解压数据、索引及缓存预留充足磁盘与内存，CPU 推理耗时会明显增加。

```powershell
git clone https://github.com/2chaochan/AeroDoctor-Agent.git
cd AeroDoctor-Agent
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

如果安装的是 Python 3.11，将创建环境命令中的 `-3.13` 改为 `-3.11`。无需激活环境，后文始终使用环境内 Python。依赖版本范围见 requirements.txt；它不是完整锁定文件。

## 2. 未上传资源与下载地址

| 资源 | 下载来源 | 放置位置 / 用途 |
| --- | --- | --- |
| Qwen3.5-9B Q4_K_M | [模型页面](https://huggingface.co/lmstudio-community/Qwen3.5-9B-GGUF) · [固定版本 GGUF](https://huggingface.co/lmstudio-community/Qwen3.5-9B-GGUF/resolve/1379f25c6b505a3fc737bd7818cb09389cf807c1/Qwen3.5-9B-Q4_K_M.gguf) | models/qwen3.5-9b/Qwen3.5-9B-Q4_K_M.gguf |
| BGE-M3 | [BAAI 官方模型](https://huggingface.co/BAAI/bge-m3/tree/5617a9f61b028005a4858fdac845db406aefb181) | models/bge-m3/，包括权重、tokenizer 和 1_Pooling/config.json |
| MaintNet 航空维修记录 | [原始 CSV](https://people.rit.edu/fa3019/technical/data/maintnet_aviation_dataset_deidentified.csv) | data/raw/maintnet/maintenance.csv |
| NGAFID 2days | [Zenodo 发布页](https://zenodo.org/records/6624956) · [2days 下载](https://zenodo.org/api/records/6624956/files/2days.tar.gz/content) | 解压到 data/raw/ngafid/2days/；可选，用于真实航班分析 |
| FAA Powerplant 手册 | [FAA 官方手册入口](https://www.faa.gov/regulations_policies/handbooks_manuals/aviation) | 查找 Aviation Maintenance Technician Handbook–Powerplant，准备下文的逐页 JSONL |
| learn-claude-code | [上游仓库](https://github.com/shareAI-lab/learn-claude-code/tree/448c75bb596917ad196cc1fb7558f459c5c50fdd) | 可选，references/learn-claude-code/；仅学习参考 |
| NGAFIDDATASET | [参考代码](https://github.com/hyang0129/NGAFIDDATASET/tree/fa7238636e9bbe3fbe6bbdbae8444f55e62e27ca) | 可选，references/NGAFIDDATASET/；不是运行时依赖 |

已有文件的大小、SHA-256 与固定来源保存在 metadata/download-manifest.json。GGUF 约 5.63 GB，BGE-M3 单份 FP32 权重约 2.27 GB，NGAFID 压缩包约 1.13 GB；下载体积和运行内存不同。当前文字排障不需要下载 mmproj 视觉投影。

### 下载 Qwen、BGE-M3 与 MaintNet

下面使用 Hugging Face 的下载库，将模型直接写入工程目录，不要求安装 Git LFS。

```powershell
.\.venv\Scripts\python.exe -m pip install huggingface_hub
New-Item -ItemType Directory -Force models/qwen3.5-9b, models/bge-m3, data/raw/maintnet, data/raw/manuals, runtime | Out-Null
.\.venv\Scripts\python.exe -c "from huggingface_hub import hf_hub_download; hf_hub_download('lmstudio-community/Qwen3.5-9B-GGUF', 'Qwen3.5-9B-Q4_K_M.gguf', revision='1379f25c6b505a3fc737bd7818cb09389cf807c1', local_dir='models/qwen3.5-9b')"
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-m3', revision='5617a9f61b028005a4858fdac845db406aefb181', local_dir='models/bge-m3', allow_patterns=['*.json','*.model','pytorch_model.bin','1_Pooling/*','README.md'])"
Invoke-WebRequest 'https://people.rit.edu/fa3019/technical/data/maintnet_aviation_dataset_deidentified.csv' -OutFile data/raw/maintnet/maintenance.csv
```

不要把 BGE-M3 压缩包直接放入模型目录就开始运行。代码需要可直接读取的 pytorch_model.bin、config.json、tokenizer 文件及 1_Pooling/config.json。若通过网页下载，保持上述目录层级。

### FAA 手册：必须单独准备

原机器的 FAA_Powerplant_TXT_RAG.zip 是项目所有者提供的整理包，**没有公开下载链接，也未上传到本仓库**。官方 PDF 可以从上表 FAA 页面获取，但仓库当前没有 PDF 转换命令。只有 PDF 或普通 TXT 时，不能直接执行建库，需要先整理成下述逐页 JSONL。

已有整理包时，将内容解压到 data/raw/manuals/，避免多套一层目录。建库实际读取：

```text
data/raw/manuals/FAA-H-8083-32B_Powerplant_pages.jsonl
```

每行一个 JSON 对象，UTF-8 编码，例如（内容为格式示例）：

```json
{"pdf_page": 1, "printed_page": "1-1", "chapter": "Chapter 1: Aircraft Engines", "source_url": "填写该页实际来源的 FAA PDF URL", "text": "填写这一页的原文，保留页码与来源对应关系"}
```

必需字段为 pdf_page、chapter、source_url、text；printed_page 可选。chapter 必须以 `Chapter 1:`、`Chapter 2:`、`Chapter 6:` 或 `Chapter 10:` 开头，当前索引器只接收这四章，并过滤少于 100 字符的页面。请按实际手册版本标注章名、PDF 页码与来源；不要为了让程序通过填入示例内容或编造引用。其他版本可以使用，但不能宣称与原验收语料一致。

整理包中的 Powerplant_RAG.txt 与 chapters_txt 可保留作阅读参考；当前建库以逐页 JSONL 为准。**缺少这个文件时，真实 RAG、模拟闭环和当前测试套件都无法完整运行**，需先获得整理包或自行转换官方手册。

### NGAFID：首次跑通可暂不下载

模拟传感器曲线由代码生成，但仍使用真实 FAA/MaintNet 知识库。需要真实航班时再执行：

```powershell
New-Item -ItemType Directory -Force data/raw/ngafid | Out-Null
Invoke-WebRequest 'https://zenodo.org/api/records/6624956/files/2days.tar.gz/content' -OutFile data/raw/ngafid/NGAFID-2days.tar.gz
tar -xzf data/raw/ngafid/NGAFID-2days.tar.gz -C data/raw/ngafid
```

确认解压后有 `data/raw/ngafid/2days/flight_header.csv`、`stats.csv`、`flight_data.pkl`。真实数据提取只接受项目约定的本地数组数据，不要替换成来源不明的 pickle。

## 3. 启动 Ollama 并导入 Qwen

推荐新机器先使用系统安装的 Ollama。打开一个单独的 PowerShell，在仓库根目录执行：

```powershell
$env:OLLAMA_MODELS = Join-Path (Get-Location) 'models/ollama'
$env:OLLAMA_HOST = '127.0.0.1:11434'
ollama serve
```

保持该窗口运行。如果 11434 已被 Ollama 桌面服务占用，可以使用现有服务；模型将保存在该服务自己的模型库中。环境变量必须设置在服务启动之前才会影响服务。

另开一个 PowerShell，进入仓库目录：

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
ollama create aerodoctor-qwen -f config/Modelfile
ollama list
Invoke-RestMethod http://127.0.0.1:11434/api/tags
```

确认模型列表中存在 aerodoctor-qwen。Modelfile 已指向 models/qwen3.5-9b 下的 GGUF，默认上下文 8192。导入方式参见 [Ollama 官方文档](https://docs.ollama.com/import)。若提示不支持模型架构，检查 Ollama 版本并更新。

仓库的 run.ps1 自动启动路径固定为 `runtime/ollama/ollama.exe`。使用可移植版时，把官方 Windows ZIP **完整解压**到 runtime/ollama，保留随包的依赖目录；仅复制 exe 可能缺失运行库。使用系统安装版时，先按上述方法手动启动并导入模型，再执行后文 Python 入口即可。

## 4. 生成传感器数据并建立 RAG

确认 FAA JSONL、MaintNet CSV 与 BGE-M3 权重就位，再执行：

```powershell
.\.venv\Scripts\python.exe -X utf8 app.py prepare --vectors
```

此命令生成三个主题的模拟传感器记录、文本片段和两份 FAISS 向量索引。首次 CPU 编码可能耗时较长；相同来源及编码配置的索引可复用。原环境生成 816 个手册片段、6169 条维修案例；自备手册可能得到不同数量。

需要真实 NGAFID 航班时，解压数据后执行：

```powershell
.\.venv\Scripts\python.exe -X utf8 app.py prepare --real --vectors
```

当前提取 NGAFID-15242。原生单位尚未审核、没有可信维修前后配对，因此真实航班只能用于部分数据分析。压力和 RPM 字段存在不代表已验证对应故障；当前真实数据不支持宣称真实维修闭环成功。

## 5. 启动交互式 Harness

系统 Ollama 已运行时：

```powershell
$env:OLLAMA_HOST = 'http://127.0.0.1:11434'
$env:AERODOCTOR_MODEL = 'aerodoctor-qwen'
$env:AERODOCTOR_RETRIEVAL = 'dense'
.\.venv\Scripts\python.exe -X utf8 app.py chat
```

工作区可移植 Ollama 已配置时，也可执行 `powershell -ExecutionPolicy Bypass -File .\run.ps1`。该脚本会设置本地模型配置，必要时启动工作区服务。

看到 `你 >` 后输入自己的 Prompt，例如：

```text
用模拟数据分析发动机滑油温度异常
请说明你的候选原因及其证据
先列出排查计划，保存一条有证据引用的工作笔记
专业人员报告测量装置正常，请继续分析
我已完成处置，使用 SIM-OIL-AFTER 进行复检
确认关闭本次任务
```

也可以 `/new` 后输入“用模拟数据分析滑油压力持续下降”或“用模拟数据分析发动机转速波动”。三个模拟案例分别为 SIM-OIL、SIM-PRESSURE、SIM-RPM，各有 -AFTER 和 -PERSIST 复检记录。模拟曲线及人工报告不会被当作真实维修验证。

| 命令 | 用途 |
| --- | --- |
| /help、/cases | 查看帮助、已注册案例 |
| /status、/evidence E0001 | 查看任务与原始证据 |
| /todos、/memory | 查看工作计划、任务工作记忆 |
| /resume T-任务编号 | 恢复已保存任务 |
| /new、/exit | 新建任务、保存退出 |

反馈由用户提供，关闭需要显式确认。退出不会关闭任务，下次启动可恢复终端会话。任务状态、证据和上下文归档保存在 runtime/，默认不上传 Git。

## 6. 验证安装

### 单元与集成测试

完成手册和 MaintNet 准备后：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
```

测试使用显式词法检索或小型替身，不要求启动 Qwen，但当前测试仍会读取本地真实语料。此前环境通过 69 项测试，不能直接视为新机器已通过。

### 真实 Qwen + RAG 闭环

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evaluation.live_check --persistent
.\.venv\Scripts\python.exe -X utf8 -m evaluation.live_check --skill oil-pressure --persistent
.\.venv\Scripts\python.exe -X utf8 -m evaluation.live_check --skill engine-speed --persistent
```

这些是自动验收入口，使用真实本地模型与向量检索、预设模拟传感器和反馈，最终应到 CLOSED。日常交互使用 app.py chat。验收会写入 runtime 并更新 evaluation 下对应报告；已有报告记录的是原机器实测。

`app.py --check` 是归档完整性检查，仍包含可选视觉投影、额外手册文件和 NGAFID 的检查项；缺少这些可选项时，它不适合作为文字模拟流程能否启动的唯一判断。

## 7. 常见配置问题

| 现象 | 检查方法 |
| --- | --- |
| 找不到 .venv / Python | 在仓库根目录创建环境，使用 .venv 内 Python |
| Ollama 连接失败 | 检查服务、11434 端口及 OLLAMA_HOST；先确认 /api/tags 返回正常 |
| Local Ollama installation is missing | run.ps1 找不到工作区可移植版本；改用已运行的系统服务及 Python 入口 |
| 模型不存在 | 在当前 Ollama 服务执行 create，确认模型名是 aerodoctor-qwen |
| 手册或 maintenance.csv 不存在 | 按第 2 节准备原始语料；配置文件中的状态文字不代表文件已经下载 |
| BGE 加载失败 | 检查权重、tokenizer、Pooling 文件是否完整解压，目录是否多套一层 |
| 向量索引缺失、校验失败或过期 | 重新执行 prepare --vectors；默认不会悄悄降级为词法检索 |
| FAILED_SAFE | 查看 runtime/tasks 的 error 及 runtime/traces；修复服务或数据问题后重新开始任务 |
| 上下文超预算 | 缩小单次请求；自动压缩使用字符估算，不承诺任意长度输入都可接收 |

## 8. 工程结构与机制

- harness/：工具循环、角色权限、生命周期 Hooks、子智能体、上下文管理、状态、待办与工作记忆。
- agents/、skills/、tools/：角色说明、专业知识封装和数据/检索工具。
- rag/：BGE-M3 编码、索引构建和检索；data/processed 与 data/vector_store 可重新生成。
- evaluation/、tests/：独立真实模型验收、测试替身和测试。

主控按需使用 TodoWrite；工作记忆带证据引用、限定当前任务并随快照恢复。上下文超预算时先归档再缩短，支持分页读回。权限与 schema 管理工具边界；候选原因和检查选择仍由模型结合 Skill 与证据生成。

上游固定版本为 learn-claude-code 448c75bb596917ad196cc1fb7558f459c5c50fdd，参考 s01/s02 工具循环、s03 权限、s04 Hooks、s05 TodoWrite、s06 子智能体、s07 Skills、s08 压缩和 s09 Memory。上游 MIT 声明保存在 harness/UPSTREAM_LICENSE，其他资源见 THIRD_PARTY_NOTICES.md。当前不自动构建跨飞机长期诊断经验库，也不提供实际维修执行或适航放行功能。

请保留数据集、模型和手册的原始来源及许可说明。仓库的 LICENSE 尚待项目所有者选择。
