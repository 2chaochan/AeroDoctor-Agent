# AeroDoctor · agent-harness

基于 Agent Harness 与 Skills 的飞机故障诊断辅助系统工作区。

当前阶段：资源归档、工程目录及模块骨架。诊断、多 Agent 调用、RAG、异常分析和复检流程尚未实现。

## 运行资源检查

```powershell
cd U:\项目经历\AeroDoctor\agent-harness
python app.py --check
```

入口使用 Python 3.11+ 标准库。此命令只检查本地路径，不加载模型、不启动 Ollama，也不反序列化 NGAFID pickle。

## 工程结构

```text
agent-harness/
├── harness/             # 通用 Agent 执行循环、状态、上下文、工具和权限骨架
├── agents/              # diagnosis / decision / verifier 角色骨架
├── skills/              # 温度、滑油压力、转速三个 Skill 草案
├── tools/               # 传感器、异常分析、案例和手册检索、状态比较骨架
├── rag/                 # embedding / index / retriever 骨架
├── data/
│   ├── raw/
│   │   ├── maintnet/    # maintenance.csv 原始记录
│   │   ├── ngafid/      # 原压缩包及解压的 2days 数据
│   │   └── manuals/     # 用户 ZIP、全文 TXT、章节 TXT、页面 JSONL
│   ├── processed/      # 预留：尚未生成切分文档、标准化案例
│   └── vector_store/   # 预留：尚未构建向量索引
├── models/              # Qwen GGUF、视觉投影、BGE-M3（已解压并保留原 ZIP）
├── installers/          # Python 3.11、Git、Ollama 安装包
├── references/          # 两份完整参考源码及各自原始 ZIP、LICENSE
├── config/resources.json
├── metadata/            # 下载来源、原始哈希、迁移路径与资源核验记录
├── evaluation/          # 评测预留
├── tests/               # 单元与集成测试预留
├── app.py
├── requirements.txt
├── LICENSE
└── THIRD_PARTY_NOTICES.md
```

## 数据与模型说明

- 所有资源路径集中在 config/resources.json，均相对当前项目根目录。
- MaintNet 保留 6,169 条原始 PROBLEM/ACTION 记录，仅重命名文件，未清洗。
- NGAFID 仅使用 2days 子集：flight_header.csv、stats.csv、flight_data.pkl；未运行参考 notebook 或加载 pickle。
- FAA 页面 JSONL 与按章节 TXT 属于用户已有提取结果，作为原始输入保存；未重复切分或生成向量。
- Qwen 保存 Q4_K_M 主权重和配套视觉投影；尚未导入 Ollama。
- BGE-M3 已保存为可供后续本地加载的完整目录，原 ZIP 仍保留。
- 参考教程保留完整上游目录，不将教程章节直接混入 harness/，后续按模块实现。
- 大模型、数据、安装包与参考仓库默认通过 .gitignore 排除，避免误提交大文件。

## 下一阶段

实现 llm_client、工具注册与最小 agent_loop，再接入传感器查询、手册及案例检索；最后串联诊断、决策、校验和模拟复检。

三个 SKILL.md 当前是项目能力约定草案，待工具完成后接入加载器。当前入口不生成诊断或维修建议。

本工程尚未选择开源许可证；第三方授权说明见 THIRD_PARTY_NOTICES.md。
