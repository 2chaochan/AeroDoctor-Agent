# 第三方资源

- learn-claude-code：shareAI-lab，原 MIT LICENSE 保留在 references/learn-claude-code/LICENSE。
- NGAFIDDATASET：hyang0129，原 GPL-3.0 LICENSE 保留在 references/NGAFIDDATASET/LICENSE。当前作为参考源码单独保存，尚未并入业务代码。
- MaintNet：原始匿名航空维修记录；使用时引用并致谢 MaintNet。来源见 metadata/download-manifest.json。
- NGAFID：Zenodo 6624956 的 2days 子集；引用及使用条件以原始发布页为准。
- BGE-M3：BAAI/bge-m3，保留模型 README 和固定版本的下载来源。
- Qwen3.5-9B：lmstudio-community 提供的 GGUF 量化文件及视觉投影，原始模型来自 Qwen；来源、版本与校验值见下载清单。
- FAA 手册：用户提供的 TXT/RAG ZIP，保留原始提取说明及清单。
- Python、Git、Ollama：原发布方安装包，仅归档，未在本次操作中安装。

本项目的 LICENSE 尚待项目所有者选择，不替代上述资源各自的使用条件。

本轮 Harness 适配 learn-claude-code s01–s09 的机制；SkillLoader 类直接来自 s07。上游固定 commit 为 448c75bb596917ad196cc1fb7558f459c5c50fdd，MIT 全文另存在 harness/UPSTREAM_LICENSE。未复制 NGAFID 参考仓库的 GPL 业务代码。

本轮待办参考 s05_todo_write/code.py，压缩参考 s08_context_compact/code.py；任务工作笔记借鉴 s09_memory 的持久化与按需读取思想，未复制其跨任务自动记忆提取或团队调度。Hooks 与权限参考 s04_hooks、s03_permission。
