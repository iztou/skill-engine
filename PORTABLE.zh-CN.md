# 独立安装与迁移

[English](PORTABLE.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

在 macOS 或 Linux 上准备 Python 3.11 及以上版本。关键词路由、分段补读、HTTP 和控制台只需标准库。安装过程不注册服务，不修改 Agent 配置，也不要求本机有 Skills Manager。

## 第一次使用

从源码安装时，在项目根目录运行下列命令。使用新的专用目录。想先试用四个示例技能，见[离线体验](README.zh-CN.md#离线体验)。

```sh
SE_HOME="$HOME/.local/share/skill-engine"
SE_APP="$SE_HOME/skill-engine.pyz"
SE_WORK="$SE_HOME/workspace"
./setup.sh --standalone --home "$SE_HOME"
python3 "$SE_APP" doctor
python3 "$SE_APP" console --open
```

若已下载单文件发行附件，将文件放在 `dist/` 后可用 `python3 dist/skill-engine.pyz install --home "$SE_HOME"` 代替上面的 `./setup.sh` 命令。源码目录不含预构建文件。已有普通技能库可在安装时传 `--library /绝对路径/技能库`，已有工作区可传 `--workspace /绝对路径/工作区`。保留命令返回的实际路径，后续维护使用该路径。安装不会覆盖同名应用或配置。

只有 wheel 时，在仅含本次发行附件的目录中运行以下命令，或将通配符替换为单个 wheel 的实际路径。使用尚未被占用的安装目录。

```sh
SE_HOME="$HOME/.local/share/skill-engine"
SE_APP="$SE_HOME/skill-engine.pyz"
SE_WORK="$SE_HOME/workspace"
python3 -m venv .engine-env
.engine-env/bin/python -m pip install --no-index --no-deps ./skill_engine_local-*.whl
.engine-env/bin/skill-engine install --home "$SE_HOME"
```

### 刚装好为什么是 0 个技能

默认库是空的 `$SE_HOME/skills`。每个技能放在下一层独立目录的 `SKILL.md` 中。下面的例子使用新目录，已有同名目录时跳过写入。

```sh
mkdir "$SE_HOME/skills/local-demo" && printf '%s\n' \
  '---' 'name: local-demo' 'description: 本地演示' '---' '# 示例指南' \
  > "$SE_HOME/skills/local-demo/SKILL.md"
python3 "$SE_APP" route local-demo --read
python3 "$SE_APP" route local-demo --segmented
```

下一次请求会重新检查库。技能名取自头部的 `name`，缺省时采用目录名。使用 UTF-8 文本，单份指南上限 96 KiB。手动调用标记 `disable-model-invocation: true` 会阻止自动加载。同名冲突暂停使用。损坏、空白或不合规的条目计入 `doctor` 的 `invalid_entries`。不会跟随链接将其他目录作为本地技能。

在控制台「技能来源」中可以单独登记外部和项目技能。为项目技能指定项目根目录和技能目录，只有在该根目录内发起请求时才会参与路由。安装入口保留调用者的工作目录。跨机器复制时请重新核对登记涉及的绝对路径、宿主和能力条件。

### 两种入口的默认范围

| 入口 | 库与工作区 |
|---|---|
| 安装后的 `$SE_APP` | 默认读取相邻的 `skill-engine.json`。再次指定同一 `--home` 仍沿用安装时配置的工作区，包括自定义工作区。默认的相对路径可以随安装目录一起移动。 |
| 发行版 pyz、wheel 命令行、`python3 -m skill_engine` 或 `./engine` | 默认使用 Skills Manager。传入 `--home "$SE_HOME"` 即可使用对应的独立安装及其工作区。源码目录下的 `.console` 是 `./engine console` 的后备路径。 |

显式传入的 `--workspace "$SE_WORK"` 优先。切换独立安装后，策略和路由记录归属目标安装的工作区。对 Skills Manager 库，路由命令需传入 `--workspace` 才能共用控制台策略。治理分析仅读取已有统计，扫描备份时不会继承在线工作区。备份、迁移等维护命令仍需按下文指定路径。

`doctor` 中的 `backend` 应是 `directory` 或 `manager`。普通目录模式必须有独立安装标记。数据库损坏、标记异常或两个来源重叠时直接报错。请勿将安装放进 Skills Manager 管理的技能库。语义检索需要另备本地模型和依赖，MCP 需要 SDK。源码中的无参数 `./setup.sh` 会联网准备语义环境。

## 备份、恢复和迁移

先关闭使用该工作区的写入进程，尤其在升级前。以下命令分别演示备份、恢复到新目录，以及直接复制并迁移到另一个新目录。备份文件放在工作区之外，已有文件和目标目录都会被拒绝。

```sh
python3 "$SE_APP" backup --workspace "$SE_WORK" --out "$HOME/skill-engine-backup.zip"
python3 "$SE_APP" restore --archive "$HOME/skill-engine-backup.zip" --workspace "$HOME/skill-engine-restored"
python3 "$SE_APP" migrate --workspace "$SE_WORK" --out "$HOME/skill-engine-migrated"
python3 "$SE_APP" doctor --workspace "$HOME/skill-engine-migrated"
```

两个 SQLite 数据库使用在线备份接口，包含已提交的 WAL 记录。备份还保留来源登记、上一份登记、已批准指南快照与历史。备份未加密，可能含技能正文、路径、策略和使用记录，请按私有数据保存。只恢复可信来源的文件。SHA-256 校验能发现内容变化，无法证明提供者身份。

归档不含技能库、外部源目录、模型、生成的 Agent 入口、应用本体或本机短期运行计数。换机时需单独迁移技能库。恢复或迁移不会切换运行中的服务，会清除工作区中旧入口的引用。返回值 `adapters_to_restage` 表示需要从「Agent 接入」重新生成入口的数量。先用 `--workspace` 验证新目录，再按需选择它。还原至全新机器时可以先用发行包执行 `restore`，再用 `install --workspace` 指向恢复结果。

只接受预期文件、完整数据库及版本历史。归档上限为 8192 项，工作区数据总量上限为 512 MiB。恢复会先在临时目录校验文件并迁移数据库，全部通过后才发布新目录。

## 升级和卸载

下面假设已在 `dist/` 放入新版本。用**新发行包**执行升级。升级先保存新备份，再迁移工作区和更新独立应用。只升级工作区时省略 `--home`。独立应用被手工修改后会保留原文件并停止操作。

```sh
python3 dist/skill-engine.pyz upgrade --home "$SE_HOME" --workspace "$SE_WORK" --backup "$HOME/skill-engine-before-upgrade.zip"
python3 "$SE_APP" doctor
python3 dist/skill-engine.pyz uninstall --home "$SE_HOME"
```

最后一条命令只预览。确认结果后追加 `--apply`，只移除安装程序维护的 `skill-engine.pyz` 和 `skill-engine.json`。工作区和技能库保留在原处。若另装了 wheel，可在对应虚拟环境运行 `python -m pip uninstall skill-engine-local`。

## 本地发布验收

```sh
python3 -B -m unittest discover -s tests -p 'test_portab*.py'
out="$(mktemp -d)"
python3 -B build_zipapp.py --wheel --out-dir "$out"
python3 -B tests/portable_smoke.py --pyz "$out/skill-engine.pyz" --wheel "$out"/*.whl
```

只构建 pyz 时省略 `--wheel`。完整构建需要本地 setuptools 77 以上或已有构建依赖缓存的 uv。构建输入只包含包模块、Web 资源、规则、许可文件、第三方说明和发行元数据。使用相同工具链和源码时，可在另一目录用 `--out-dir` 重建并比较 `SHA256SUMS`。验收脚本使用临时 HOME、空虚拟环境和本机随机端口，逐一验证安装、规则读取、分段路由、控制台资源、升级、恢复、迁移和卸载。
