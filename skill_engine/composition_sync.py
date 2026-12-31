"""Preview, confirmation and compensating recovery for the two-source pilot."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from . import composition as data, composition_builder as builder
from .composition import MEMBERS, NAME
from .manager_actions import ManagerActions
from .policy import SHARED, codex_switches
from .workspace import Conflict


STEPS = {
    "create": ["保存原件 ID、Git 来源和共享部署记录。",
               "生成独立组合包，登记为本地来源并核验新旧入口。",
               "预演部署，撤下两个原件，部署并验证组合入口。"],
    "sync": ["核对原件版本、目录指纹和已发布的完整组合包。",
             "保存快照，按原 ID 刷新本地组合包，核验部署和原件绑定。"],
    "restore": ["预演恢复原件部署，撤下组合入口。",
                "按原有范围恢复两个最新 Git 原件。保留未部署的组合包和历史。"],
    "recover": ["核对中断日志与当前文件。", "恢复操作前的包和部署，核验后关闭中断记录。"],
}
ERRORS = (ValueError, OSError, RuntimeError, KeyError, TypeError, sqlite3.Error)


def _exists(path):
    return path.exists() or path.is_symlink()


def _verified(path, version):
    files = builder.read_package(path)
    if builder.digest(files) != version:
        raise ValueError("组合包存在未登记的本地修改，已停止覆盖。")
    return files


def _fingerprint(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@contextmanager
def _lock(home):
    import fcntl
    root = data.folder(home)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(root / "operation.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Conflict("另一个窗口正在处理组合。") from exc
        yield


class Compositions:
    """An executable can only come from trusted process arguments, never HTTP input."""

    def __init__(self, home, cli=None):
        self.home = Path(home).expanduser().resolve(strict=True)
        self.target = self.home.parent / ".agents" / "skills"
        self.cli = ManagerActions(self.home, cli) if cli else None

    def call(self, action, params):
        if action == "composition_status" and not params:
            return self.status()
        if action == "composition_preview" and set(params) == {"op"}:
            return self.preview(**params)
        if action == "composition_apply" and set(params) == {"op", "token"}:
            return self.apply(**params)
        raise ValueError("无效的组合请求。")

    def _info(self):
        return dict(name=NAME, state="blocked", message="", action="", actions=[],
                    agents=[], shared=[], targets=[], members=[], deployed=False,
                    version="", history=[], writable=bool(self.cli),
                    restriction="" if self.cli else "当前仅预览。启动时指定 --composition-cli 才能确认变更。")

    @staticmethod
    def _state(info, state, message, *ops):
        info.update(state=state, message=message, actions=list(ops), action=ops[0] if ops else "")

    def _scope(self, agents):
        if self.cli:
            return self.cli.check(agents, self.target)
        return sorted(SHARED - set(agents))

    def _inspect(self, info):
        state = data.read_state(self.home)
        pending = (state or {}).get("pending")
        record = state["goal"] if pending else state
        if record:
            info.update(history=record["history"], version=record["version"])
        entries = data.records(self.home)
        members = [entries[name] for name in MEMBERS if name in entries]
        local = entries.get(NAME)
        info.update(members=members, deployed=bool(local and local["deployed"]))
        if len(members) != 2:
            self._state(info, "blocked" if record else "unavailable",
                        "需要库中两个可用的 Git 原件 ponytail-audit 和 ponytail-review。")
            return
        agents = record["agents"] if record else members[0]["agents"]
        if not agents or not isinstance(agents, list) or agents != sorted(set(agents)):
            raise ValueError("需要两个已部署到相同 Agent 的原件。")
        data.verify_links(self.home, entries, agents)
        info.update(agents=agents, targets=[str(self.target / n) for n in (*MEMBERS, NAME)],
                    shared=self._scope(agents))
        if record and (record["binding"] != data.binding(members)
                       or record["members"] != {m["name"]: m["id"] for m in members}
                       or record["root"] != str(self.target)):
            raise ValueError("原件 ID、Git 来源或部署目录已变化，需重新核对。")
        if local and (not record or record["id"] and record["id"] != local["id"]):
            raise ValueError("组合入口 ID 不匹配，未接管现有技能。")
        if record and record["id"] and not local:
            raise ValueError("组合入口的中央登记丢失。")
        if pending:
            self._state(info, "interrupted", "上次操作未完成，请先核对并恢复。", "recover")
            return dict(state=state, entries=entries, old={}, files={})
        active = bool(state and state["active"])
        data.verify_layout(entries, agents, active)
        source = data.folder(self.home) / "source" / NAME
        if source.resolve() != source:
            raise ValueError("生成目录含链接。")
        old = {}
        if state:
            old = _verified(self.home / "skills" / NAME, state["version"])
            _verified(source, state["version"])
            _verified(self._snapshot(state["version"]), state["version"])
        elif _exists(source):
            raise ValueError("生成目录已有未知内容。")
        if len({(m["repo"].casefold(), m["branch"]) for m in members}) != 1:
            raise ValueError("两个成员需要来自同一 Git 仓库和分支。")
        if (not members[0]["revision"] or members[0]["revision"] != members[1]["revision"]
                or any(m["failed"] or m["update"] in ("error", "source_gone", "failed") for m in members)):
            raise ValueError("原件未处于同一可用提交，请先用 Skills Manager 检查并更新两个 Git 原件。")
        self._check_switches()
        versions = {m["name"]: [m["revision"], m["hash"]] for m in members}
        try:
            files = builder.build({n: self.home / "skills" / n for n in MEMBERS})
        except ValueError as exc:
            if not active:
                raise
            self._state(info, "blocked", f"不能重建组合。{exc}", "restore")
            return dict(state=state, entries=entries, old=old, files={}, versions=versions)
        if active:
            if files != old or state["sources"] != versions or state["template"] != builder.VERSION:
                reason = "原件或模板已变化，请预览更新。" if old != files else "仅来源版本变化，确认后只更新记录。"
                self._state(info, "pending", reason, "sync", "restore")
            else:
                self._state(info, "synced", "已核对当前本地原件、组合内容和部署。", "restore")
        elif state:
            self._state(info, "restored", "两个原件已恢复部署。可复用原组合登记。", "create")
        else:
            self._state(info, "available", "两个 Git 原件均可用于试点。", "create")
        return dict(state=state, entries=entries, old=old, files=files, versions=versions)

    def _check_switches(self):
        rules = codex_switches(Path(os.environ.get("CODEX_HOME") or self.home.parent / ".codex") / "config.toml")
        if rules is None:
            raise ValueError("无法核验 Codex 的禁用规则。")
        for name in (*MEMBERS, NAME):
            paths = (name, self.home / "skills" / name / "SKILL.md", self.target / name / "SKILL.md")
            if not next((value for key, value in reversed(rules) if key in paths), True):
                raise ValueError(f"{name} 已被显式禁用，组合不能改变该设置。")

    def status(self):
        info = self._info()
        try:
            self._inspect(info)
        except ERRORS as exc:
            self._state(info, "blocked", str(exc) if isinstance(exc, ValueError)
                        else "无法核验库、来源或组合记录，请检查本地文件。")
        return info

    def _plan(self, op):
        if not isinstance(op, str) or op not in STEPS:
            raise ValueError("不支持的组合操作。")
        info = self._info()
        view = self._inspect(info)
        if op not in info["actions"]:
            raise ValueError("当前状态不允许此操作，请重新检查。")
        state = view["state"]
        warnings = []
        if op in ("create", "restore", "recover") and not (op == "recover" and state["pending"] == "sync"):
            warnings.append("将切换共享目录入口，所有读取此目录的 Agent 都会受影响。切换过程可能短暂无入口。")
        if op == "restore" and info["state"] == "blocked":
            warnings.append(info["message"] + " 解除后将直接部署当前 Git 原件，含新附件或依赖，请先核实其内容。")
        if op == "create":
            warnings.append("原生旧命令会撤下。ponytail-help 和 ponytail-gain 中可能仍有旧名称。")
        if op in ("sync", "create"):
            diff = builder.diff(view["old"], view["files"])
        else:
            diff = ""
        steps = STEPS[op]
        if op == "sync" and not diff:
            steps = ["更新 Git 提交与目录指纹记录，组合包及链接保持不变。"]
        plan = dict(op=op, steps=steps, warnings=warnings, diff=diff,
                    **{k: info[k] for k in ("agents", "shared", "targets", "writable", "restriction")})
        if self.cli and op in ("create", "restore"):
            self._preflight(view["entries"], info["agents"], op == "create")
        plan["token"] = _fingerprint([str(self.home), self.cli.stamp if self.cli else None, state,
                                      view["entries"], builder.VERSION, builder.digest(view["files"]), plan])
        return plan, view

    def preview(self, op):
        return self._plan(op)[0]

    def _preflight(self, entries, agents, active, execute=False):
        for action, names in (("undeploy", MEMBERS if active else (NAME,)),
                              ("deploy", (NAME,) if active else MEMBERS)):
            uids = [entries[k]["id"] for k in names if k in entries and
                    (entries[k]["deployed"] if action == "undeploy" else entries[k]["agents"] != agents)]
            if uids:
                self.cli.change(action, uids, agents, dry=not execute)

    def _snapshot(self, version):
        path = data.folder(self.home) / "versions" / version
        if path.resolve() != path:
            raise ValueError("快照路径含链接。")
        return path

    def _publish(self, files, allowed):
        """Persist a verified snapshot first, then swap the private local input."""
        root = data.folder(self.home)
        version = builder.digest(files)
        snapshot = self._snapshot(version)
        source = root / "source" / NAME
        for dest in (snapshot, source):
            if dest.resolve() != dest:
                raise ValueError("生成路径不可信。")
            if _exists(dest):
                actual = builder.digest(builder.read_package(dest))
                if actual == version:
                    continue
                if dest == snapshot or actual not in allowed:
                    raise ValueError("快照或生成源已被编辑。")
            dest.parent.mkdir(mode=0o700, exist_ok=True)
            with TemporaryDirectory(dir=root, prefix=".build-") as tmp:
                package = Path(tmp) / NAME
                (package / "references").mkdir(parents=True)
                for rel, body in files.items():
                    (package / rel).write_bytes(body)
                _verified(package, version)
                if _exists(dest):
                    os.replace(dest, Path(tmp) / "previous")
                os.replace(package, dest)
            _verified(dest, version)

    def _goal(self, op, plan, view):
        state = view["state"]
        if op == "restore":
            return dict(state, active=False)
        members = [view["entries"][n] for n in MEMBERS]
        return dict(schema=1, name=NAME, id=state["id"] if state else "", active=True,
                    members={m["name"]: m["id"] for m in members}, binding=data.binding(members),
                    version=builder.digest(view["files"]), sources=view["versions"],
                    template=builder.VERSION, root=str(self.target), agents=plan["agents"],
                    history=state["history"] if state else [])

    def _validate(self, goal, *, verify_sources=False):
        self._check_switches()
        entries = data.records(self.home)
        data.verify_links(self.home, entries, goal["agents"])
        members = [entries[n] for n in MEMBERS]
        if (goal["binding"] != data.binding(members) or goal["root"] != str(self.target)
                or goal["members"] != {m["name"]: m["id"] for m in members}
                or goal["id"] and entries.get(NAME, {}).get("id") != goal["id"]):
            raise ValueError("操作期间技能身份发生变化。")
        if verify_sources and any([m["revision"], m["hash"]] != goal["sources"][m["name"]]
                                  for m in members):
            raise Conflict("原件已变化。")
        return entries

    def _refresh(self, goal, old_hash, *, undo=False):
        def verify():
            self._validate(goal, verify_sources=not undo)
            _verified(self.home / "skills" / NAME, old_hash)
            _verified(data.folder(self.home) / "source" / NAME, goal["version"])

        self.cli.refresh(goal["id"], verify)

    def _switch(self, goal, shared, op, *, undo=False):
        agents = goal["agents"]
        check_sources = not undo and goal["active"]
        entries = self._validate(goal, verify_sources=check_sources)
        if NAME in entries:
            _verified(self.home / "skills" / NAME, goal["version"])
        if self._scope(agents) != shared:
            raise Conflict("共享使用方已变化。")
        if op != "sync":
            if not undo:
                data.verify_layout(entries, agents, op == "restore")
            self._preflight(entries, agents, goal["active"])
            if self._validate(goal, verify_sources=check_sources) != entries or self._scope(agents) != shared:
                raise Conflict("预演后部署状态已变更。")
            self._preflight(entries, agents, goal["active"], execute=True)
        final = self._validate(goal, verify_sources=check_sources)
        data.verify_layout(final, agents, goal["active"])
        if NAME in final:
            _verified(self.home / "skills" / NAME, goal["version"])

    def _commit(self, record, action):
        event = dict(action=action, at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     version=record["version"])
        data.save(self.home, dict(record, history=[event, *record["history"]][:20]))

    def _recover(self, journal, shared):
        goal, old = journal["goal"], journal["previous"]
        entries = self._validate(goal)
        local = entries.get(NAME)
        restore = old or dict(goal, active=False, id=local["id"] if local else "")
        self._validate(restore)
        if self._scope(restore["agents"]) != shared:
            raise Conflict("恢复时的共享范围已变化。")
        if local:
            if local["hash"] not in {restore["version"], goal["version"]}:
                raise ValueError("组合内容已被外部修改，请先核实。")
            before = _verified(self._snapshot(restore["version"]), restore["version"])
            self._publish(before, {goal["version"]})
            if local["hash"] != restore["version"]:
                self._refresh(restore, local["hash"], undo=True)
        self._switch(restore, shared, journal["pending"], undo=True)
        if restore["id"]:
            self._commit(restore, "recover")
        else:
            # Registration never took place. Only discard our verified, unpublished input.
            source = data.folder(self.home) / "source" / NAME
            if _exists(source):
                _verified(source, goal["version"])
                with TemporaryDirectory(dir=data.folder(self.home)) as tmp:
                    os.replace(source, Path(tmp) / NAME)
            (data.folder(self.home) / "state.json").unlink()

    def apply(self, op, token):
        if not self.cli:
            raise PermissionError("当前只允许预览。")
        if not isinstance(token, str) or not token.isascii() or len(token) != 64:
            raise Conflict("缺少有效预览。")
        with _lock(self.home):
            plan, view = self._plan(op)
            if not hmac.compare_digest(token, plan["token"]):
                raise Conflict("预览已失效。")
            state = view["state"]
            if op == "recover":
                self._recover(state, plan["shared"])
            else:
                goal = self._goal(op, plan, view)
                journal = dict(schema=1, pending=op, goal=goal, previous=state)
                data.save(self.home, journal)
                try:
                    if op != "restore":
                        if view["files"] != view["old"]:
                            self._publish(view["files"], {state["version"]} if state else set())
                            self._validate(goal, verify_sources=True)
                            if not goal["id"]:
                                goal["id"] = self.cli.install()
                                data.save(self.home, journal)
                            else:
                                self._refresh(goal, state["version"])
                        _verified(data.folder(self.home) / "source" / NAME, goal["version"])
                    self._switch(goal, plan["shared"], op)
                    self._commit(goal, op)
                except Exception as exc:
                    try:
                        self._recover(journal, plan["shared"])
                    except Exception as recovery:
                        raise ValueError("操作中断，已保留日志。请核对文件后预览恢复。") from recovery
                    raise ValueError(f"操作失败，已恢复原部署。{exc}") from exc
        return self.status()
