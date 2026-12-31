# 路由评测与回归

[English](QUALITY.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

[冻结结果](QUALITY_RESULTS.zh-CN.md)记录早期两种策略的比较。历史候选未达到当时的准确率与误触发门槛，因此默认使用 `stable`。这些成绩反映当时的输入清单与评分规则，不能用作本版本的效果保证。

## 运行离线示例

下载源码后，在项目根目录用 Python 3.11 或更高版本运行以下命令。

```sh
python3 -B examples/demo/evaluate.py
```

[示例脚本](examples/demo/evaluate.py)用仓库自带的[四个技能](examples/demo/README.zh-CN.md)测试六条英文提示。它只依赖 Python 标准库，使用 `stable` 策略和关键词检索，退出时自动清理临时工作区。

预期结果为**答对 6/6，误触发 0/2**。四道题包含对应技能名称里的单词，另外两道分别要求翻译“release notes”和计算加法，都应返回 `none`。JSON 逐题列出预期技能、实际决策、选中的技能和原因。只要有一道题与预期不符，命令就以状态码 1 退出。

示例只检查这几条提示的路由结果，无法据此判断引擎能否识别不同说法、严格执行读取权限，或帮助代理完成任务。历史验收题还包含受限读取测试，要求准确率至少为 90%、误触发率低于 3%，且无策略违规。

## 离线复算

```sh
python3 -B tests/quality_failures.py | cmp - QUALITY_RESULTS.md
python3 -B tests/quality_failures.py --lang zh-CN | cmp - QUALITY_RESULTS.zh-CN.md
python3 -B -m unittest discover -s tests -p 'test_quality_failures.py'
python3 -B -m unittest discover -s tests -p 'test_render_v3_review.py'
```

[配对快照](tests/quality/paired-v1.json)只保留评分所需的决策、实现选择与读权限诊断。前两条命令用原评判器重算 240 道首批题和 224 道独立验收题，分别与英文和中文报告逐字节比对。回归数据中的任务是测试输入。重新计算历史评分无需真实库或模型。

报告渲染另有三组合成回放，分别覆盖 v2、v3、v4 各 300 题。[输入说明](tests/fixtures/README.zh-CN.md)区分离线夹具和只有持有原始归档时才能运行的额外核对。公开版没有附带个人对话或实验原始输出。

## 公开题库与历史成绩

离线题中有 25 条改用虚构的图书检索助手项目，保留题号、语言、任务类型和权限条件。另有一条桌面基准任务和一条混合会话题使用相同的示例技能。相关题目、预期答案和历史配对决策统一使用 `demo-mock-interview`。公开快照省略原技能库规模，配对时仍校验两次运行的库规模和输入一致。

[公开版清单](tests/quality/public-edition.json)列出改动的题号及原版和公开版的摘要。`.first.json` 保留原始首测声明。公开回归使用当前题面及其校验值。历史成绩来自原始运行，重算用题号和保留的决策核对得分，不代表使用新题面重新调用模型。请将私有原题和历史回放放在仓库外，按[归档说明](tests/fixtures/README.zh-CN.md)单独复核。

[模拟面试指南](tests/fixtures/skills/demo-mock-interview/SKILL.md)和[备用练习题](tests/fixtures/skills/demo-mock-interview/references/practice.md)仅用于隔离测试。它们不会加入四技能演示或修改本机技能。混合会话题的另一目标仍需对应的测试库。

## 在自己的库运行

在项目根目录从 `examples.demo.evaluate` 导入 `evaluate`。调用 `evaluate(library, cases)` 时，用 `pathlib.Path` 指定技能目录，将 `(题号, 提示词, 预期技能名)` 组成的列表传给 `cases`。无需技能时将预期技能名填为 `None`。题目和报告请保存在私有目录。比较两种策略时，固定技能清单、题集、授权、模型与软件版本。

### 历史开发题集

仅在已有兼容测试环境时运行 [quality_eval.py](tests/quality_eval.py) 的 `--suite dev`。这 48 道[开发题](tests/quality/development.json)仅供诊断，示例库中的四个技能无法覆盖题目要求。

`--home` 指向测试安装根目录，`--workspace` 指向已初始化的隔离工作区。评测器以只读方式打开其中的 `console.sqlite`。所选代理须已启用，技能清单应包含题目指定的目标，包括 `deploy-to-vercel` 和 `meeting-notes`。工作区的 `sources.toml` 还须为该代理注册 `openbot-export` 的两个动态实现，标签分别为 `迁移 Hermes Agent` 和 `迁移 Grok Bot`，两份指南的指纹须有效且不同。

将下面的两个路径替换为测试环境中的实际路径。该命令使用关键词检索。如需混合检索，请使用已安装语义依赖的 Python 环境，并将 `--lexical` 换成 `--model /path/to/local-model`。

```sh
python3 -B tests/quality_eval.py --suite dev --agent codex --lexical \
  --home /path/to/test-installation --workspace /path/to/existing-workspace
```

## 已公开的回归题

v14 和 v15 已完成首测，公开题目**仅用于回归测试**。两版共含 600 道离线题（[v14](tests/quality/acceptance-v14.json)、[v15](tests/quality/acceptance-v15.json)）和 72 项桌面任务（[v14](tests/desktop_v14_cases.json)、[v15](tests/desktop_v15_cases.json)）。

首测时的[评测约定](tests/quality/dependency-study.json)保留原有评分门槛和禁止用题目调优的限制。题目与预期答案现已公开，复测分数只说明回归表现。

这些题目不得用于训练、调参或后续盲测。保留原始快照、首测结果和评分规则，另行记录复测结果。下一轮盲测须单独准备未见过的新题，首测完成前不公开。

## 首批题首次测量

2026-12-29，使用同一份测试清单与混合检索，v0.12.0 和开发快照分别答对 187/240 和 193/240，策略违规分别为 1/21 和 0/21。两者在 60 道无需技能的题中均无误触发。这是历史汇总，首测的原始输入未随包提供。上面的配对快照另行记录了首批题复测和独立验收首测。

## 公开后仅对 stable 做的保护性修补回归

早期两批测试的策略冲突修正后，首批题正确数从 193/240 变为 194/240，独立验收题从 157/224 变为 159/224。后者的策略违规从 2/18 降为 0/18。两组当时仍未达到准确率门槛。原冻结记录保留修正前的评分。
