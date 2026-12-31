# 第三方软件与数据

[English](THIRD_PARTY_NOTICES.md) · **简体中文**

Skill Engine 采用 [MIT 许可证](LICENSE)。`examples/demo/skills/` 和 `tests/fixtures/skills/` 中的示例均为本项目原创的演示材料。内置路由规则和回归用例提及产品与技能名称，用于测试互操作性。提及这些名称不代表相关方为本项目背书。

## 可选软件

基础应用只依赖 Python 标准库。独立 zipapp 和 wheel 均未打包下列软件及其依赖。单独安装时，各软件沿用各自的许可证与声明。

| 软件包 | 用途 | 项目 |
| --- | --- | --- |
| NumPy | 向量运算 | [numpy](https://pypi.org/project/numpy/) |
| ONNX Runtime | 本地模型推理 | [onnxruntime](https://pypi.org/project/onnxruntime/) |
| Tokenizers | 本地分词 | [tokenizers](https://pypi.org/project/tokenizers/) |
| Model Context Protocol Python SDK | MCP 服务 | [mcp](https://pypi.org/project/mcp/) |

## 随包提供的分类器

源码快照、wheel 和 zipapp 都包含项目训练的小型线性分类器 `skill_engine/rules/roles.v1.json`，权重采用 int8 量化。源码中的 `tools/train_roles.py` 使用项目动作示例，以及已退役的 v2 至 v9 合成题中的部分样本。它排除多任务题、真实用户记录和 v14、v15 评测题。下文的 MiniLM 模型及分词器需另行下载。

## 可选模型

安装语义检索组件时，脚本会下载由 [Xenova 转换的 ONNX 版本](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/tree/2c4055b12046f11709e9df2c122e59ffbdc2f900)，原模型为 [sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)。分词器和模型权重分别下载，并按预先固定的摘要校验。源码快照、wheel 和 zipapp 均不包含这些文件。再次分发前，请查阅模型卡及适用条款。

## 外部技能库

Skills Manager、第三方 Agent 应用与上游技能库均为独立项目。导入或分析技能不会改变其许可证。报告可能包含本机路径、技能描述和输入库的原文摘录。分享报告或衍生技能前，请核对这些内容及适用声明。本项目不分发第三方技能库、个人部署数据库或原始模型对话。
