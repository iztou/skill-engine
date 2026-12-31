# 离线报告回归

[English](README.md) · **简体中文** · [技术文档](../../README.zh-CN.md#技术文档)

在源码根目录运行以下命令。默认检查不需要个人技能库、网络连接、模型或历史报告。

```sh
python3 -B -m unittest discover -v -s tests -p test_render_v3_review.py
```

[测试](../test_render_v3_review.py)使用[脱敏后的公开回归题集](../quality/)中的 v2、v3、v4 各 300 题。每批用相同规则构造两组**合成回放**。每组错两道单目标题，其中一道重叠。候选版本另有一例双目标漏项、一例纯文本误投、一例替代误投和一例受限读取。测试调用实际比对、诊断、载入和渲染流程。载入时逐一核对公开题集旁的 `.sha256`、题集文件和配对报告中的文件摘要，再验证解析后的题目摘要。测试还核对各项计数及完整 UTF-8 页面摘要。临时页面仅用于渲染回归，分数不能代表路由效果。

本地生成页面时，只有从 HTML 输出目录按固定相对路径能找到对应文件，页面才会显示该链接。用 `--out` 指定输出路径时也遵循此规则。链接不会写入自定义输入路径。历史归档核对保留原链接，以便逐字节复现当时的页面。

若有意修改渲染器，先核实配对结果、浏览器交互和页面差异，再更新 `PUBLIC_PAGES` 的预期摘要。可设置 `REVIEW_BROWSER=chrome` 启用桌面和移动视口检查，需要本机 Chrome 和 Node.js 能解析的 Playwright。

## 两项独立的历史核对

默认跳过这两项历史核对。请将原始题目、报告和渲染页面保存在仓库外的私有目录。脱敏后的题目与合成分数无法复现历史首测。

将 `REVIEW_ARCHIVE_ROOT` 指向该私有目录。在它的 `quality/` 子目录下放入待核对版本的原始 `acceptance-vN.json` 及配套的 `acceptance-vN.sha256`。历史核对只从该归档读取题面，并根据原始记录校验文件摘要和解析后的题目摘要。

- **v3 和 v4**　`v3/` 和 `v4/` 目录各需原始 `acceptance-first.json` 与 `index.html`。测试核验当时的 `.first.json` 首测记录，再逐字节比较重新生成的网页和原始存档。
- **v2**　还需将 `REVIEW_V2_SMOKE` 指向原始 **next/next** 配对回放文件。它来自同一技能库、同一策略下两个隔离工作进程的运行，格式见 [quality_v3.py](../quality_v3.py) 的 `--suite acceptance-v2`。若仅有 v2 材料，在上方的测试命令末尾添加 `-k test_external_v2_smoke`。

v2 历史断言要求 300 题，首轮两版均未解决 75 题、含回放 85 题、替代误投 4 题、越权读取 0 题、双目标完整 15 题。v2 的 stable/next 首测、v3 的后续公开回放及今日重新运行的结果均不保证符合这次历史快照。缺少原件时保留跳过状态。

单独运行 [v2 报告生成器](../render_v2_review.py)时，除 `quality/` 中的 v2 原始题集和摘要外，`v2/` 下还需提供 `acceptance-first.json`、`legacy-candidate.json`、`desktop-first.json` 和 `desktop-recheck.json`。生成器核验五份原始 JSON 后，在 `REVIEW_ARCHIVE_ROOT` 下写入 `v2/index.html`。[浏览器检查](../review_v2.cjs)使用同一目录。
