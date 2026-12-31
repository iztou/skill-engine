# 构建与验收

[English](RELEASE.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

技术预览版 `1.1.0rc13`。支持 macOS、Linux。基础应用需要 Python 3.11+。固定的语义环境使用 Python 3.12+，建议 3.13。图形化验收需要可用的浏览器。`1.4` 是治理算法的分析版本。

## 验证源码

在解压后的源码根目录执行。基础回归使用本地回环服务、临时用户目录和测试技能。需要 Git 才能完整核对来源、版本和忽略规则。没有安装可选依赖时，相关测试会列为跳过。

```sh
python3 -B -m unittest discover -s tests
python3 -B examples/demo/evaluate.py
python3 -B examples/demo/hybrid_demo.py --check
python3 -B tests/quality_failures.py | cmp - QUALITY_RESULTS.md
python3 -B tests/quality_failures.py --lang zh-CN | cmp - QUALITY_RESULTS.zh-CN.md
```

[公共回归说明](tests/fixtures/README.zh-CN.md)列出可选的旧数据校验。默认的合成回放可独立运行。历史输入未附带，不能据此宣称已复现全部历史试验。公开演示见[四个技能的离线示例](examples/demo/README.zh-CN.md)。

## 生成和核验两个安装包

准备可用的 setuptools 77+ 和 wheel，或能离线构建的 uv 缓存。下面两次构建使用相同解释器、工具版本和输入，输出写入两个独立的空目录。

```sh
out="$(mktemp -d)"
repeat="$(mktemp -d)"
(umask 022 && python3 -B build_zipapp.py --wheel --out-dir "$out")
(umask 077 && python3 -B build_zipapp.py --wheel --out-dir "$repeat")
cmp "$out/SHA256SUMS" "$repeat/SHA256SUMS"
python3 -B tests/portable_smoke.py --pyz "$out/skill-engine.pyz" --wheel "$out"/*.whl
```

在 macOS 和 Linux 上，构建 wheel 的子进程固定使用 `umask 022`，不改变当前终端设置。两次构建时外层权限掩码不同，生成的包仍应逐字节一致。

在 macOS 用 `(cd "$out" && shasum -a 256 -c SHA256SUMS)` 复核。Linux 可使用 `sha256sum -c SHA256SUMS`。只需 pyz 时省略 `--wheel`，使用 Python 标准库即可构建。只发布本次构建的文件。源码快照和安装包单独分发，校验清单用于检查文件是否变化。

两种安装包都附带[项目许可](LICENSE)和中英双语的[第三方说明](THIRD_PARTY_NOTICES.zh-CN.md)。离线冒烟测试从干净环境验证版本、安装、读取、治理、网页资源、迁移、备份恢复和卸载。详见[安装与迁移](PORTABLE.zh-CN.md)。

## 扩展验证

- 运行 `./setup.sh` 后用 `.venv/bin/python -B -m unittest discover -s tests` 覆盖语义及 MCP。使用 `.venv/bin/python -B tests/test_contract.py --require-mcp` 强制检查 MCP 契约。
- 安装 Chrome 和 Node.js 可解析的 Playwright 后，运行 `for f in tests/*_browser.cjs; do node "$f" || exit 1; done`。13 组界面检查（含中英文切换）使用临时示例库或模拟请求。没有项目虚拟环境时使用 `python3`。无需个人技能库，未安装模型时使用关键词示例。
- 如有 macOS、Skills Manager CLI 和符合条件的 Git 原件，可运行[组合集成验收](COMPOSITION.zh-CN.md#复验)。脚本使用临时库和临时 Git 仓库。试点支持组合、同步、解除与故障恢复。
- `bash tests/check_pilot.sh` 供已有专用本机试验环境的维护者使用，依赖当前构建产物、语义模型、真实客户端、已登记的测试来源和对应权限。不要在普通个人配置中为满足旧试验条件而调整部署。

## 发布前复核

检查待发布文件和全部待发布历史引用，核对署名、许可、密钥、截图、导出数据、内嵌 HTML 和链接。项目自训分类器 `skill_engine/rules/roles.v1.json` 随包分发。MiniLM 权重、分词器、个人环境、真实库、备份、令牌和未经核实的第三方原文应留在私有目录。代码和输入变更后，重新运行上述检查并替换校验清单。

检查[公开题库与历史成绩](QUALITY.zh-CN.md#公开题库与历史成绩)中的题目、预期答案、样例路径及分类器标签。原始题库、回放、完整输出和本机 Git 身份配置均须留在发布包外。若改动训练输入，使用已核实的本地模型运行 `.venv/bin/python -I -B tools/train_roles.py --model .models/mini --out "$(mktemp -d)/roles-check.json"`，检查新词表和标签，再用同一环境比较重建结果。

确认 v14、v15 仍按[公开回归题](QUALITY.zh-CN.md#已公开的回归题)使用。下一轮盲测的题目和答案须留在仓库之外，首测完成后再决定是否公开。

建立 GitHub 仓库后，启用并从报告者视角核对私密漏洞报告入口，或在[安全与隐私](SECURITY.zh-CN.md#反馈问题)的两种语言版本中公布有效的私密联系渠道。发布前复核这条路径。
