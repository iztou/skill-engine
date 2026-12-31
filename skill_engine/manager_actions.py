"""Narrow Skills Manager 1.51 adapter for the Ponytail pilot. No DB writes."""
import json
import os
from pathlib import Path
import re
import subprocess

from .composition import NAME, folder


class ManagerActions:
    def __init__(self, home, executable):
        self.home = Path(home)
        self.cli = Path(executable)
        user = Path.home().resolve(strict=True)
        if (self.home != user / ".skills-manager" or self.home.resolve() != self.home
                or (self.home / "skills").resolve() != self.home / "skills"
                or not (self.home / "skills-manager.db").is_file()
                or (self.home / "skills-manager.db").is_symlink()):
            raise PermissionError("只能操作当前 HOME 下已存在的默认 Skills Manager 库。")
        if not self.cli.is_absolute() or not self.cli.is_file() or not os.access(self.cli, os.X_OK):
            raise ValueError("请提供 Skills Manager CLI 可执行文件的绝对路径。")
        self.cli = self.cli.resolve(strict=True)
        self.stamp = self._stamp()

    def _stamp(self):
        info = self.cli.stat()
        return [str(self.cli), info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size]

    def _run(self, *args):
        if self.stamp != self._stamp():
            raise ValueError("Skills Manager CLI 已变化，请重新预览。")
        env = dict(os.environ, HOME=str(self.home.parent), CFFIXED_USER_HOME=str(self.home.parent),
                   GIT_TERMINAL_PROMPT="0")
        try:
            p = subprocess.run([self.cli, "--json", *args], stdin=subprocess.DEVNULL,
                               cwd=self.home.parent, env=env, capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Skills Manager 未完成操作，请核对部署状态。") from exc
        if p.returncode:
            try:
                code = json.loads(p.stderr).get("code")
            except (ValueError, AttributeError):
                code = None
            if code == "TARGET_CONFLICT":
                raise ValueError("Skills Manager 检测到部署冲突，未强行覆盖。")
            raise ValueError(f"Skills Manager {' '.join(args[:2])} 失败，请核对库及部署状态。")
        try:
            return json.loads(p.stdout)
        except ValueError as exc:
            raise ValueError("Skills Manager 返回格式异常。") from exc

    def check(self, agents, target):
        # --skills-root selects a separate metadata DB even for the same directory.
        status = self._run("repo", "status")
        expected = {"base_dir": self.home, "skills_dir": self.home / "skills",
                    "db_path": self.home / "skills-manager.db"}
        if any(status.get(k) != str(v) for k, v in expected.items()):
            raise ValueError("CLI 和控制台使用了不同的中央库。")
        all_agents = self._run("agents", "list")
        clients = {a["key"]: a for a in all_agents if a["installed"]}
        readers = set()
        for key in agents:
            if (not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", key)
                    or key not in clients or not clients[key]["enabled"]
                    or clients[key]["skills_dir"] != str(target)):
                raise ValueError("Agent 的安装、启用状态或共享路径已变更。")
            readers.update(clients[key].get("read_by", []))
        readers.update(k for k, v in clients.items() if str(target) in v.get("also_reads", [])
                       or v["skills_dir"] == str(target))
        return sorted(readers - set(agents))

    def install(self):
        path = folder(self.home) / "source" / NAME
        report = self._run("skills", "install", "--local", str(path))
        if (not report.get("ok") or report.get("name") != NAME or report.get("synced")
                or report.get("source_type") != "local"
                or report.get("central_path") != str(self.home / "skills" / NAME)):
            raise ValueError("新组合包的登记不符合预览。")
        return report["skill_id"]

    @staticmethod
    def _id(value):
        if not isinstance(value, str) or not re.fullmatch(r"[\w][\w.-]{0,127}", value, re.ASCII):
            raise ValueError("无效的技能 ID。")
        return value

    def refresh(self, uid, verify):
        """Update the one generated local source. Git updates stay with the user."""
        uid = self._id(uid)
        for args in [("check", "--offline"), ("update",)]:
            # The CLI overwrites local-source edits. Recheck after the offline scan too.
            verify()
            rows = self._run("skills", *args, uid)
            if (len(rows) != 1 or rows[0].get("skill_id") != uid or rows[0].get("source_type") != "local"
                    or rows[0].get("name") != NAME
                    or any(rows[0].get(k) for k in ("error", "skipped", "held_back_removals",
                                                     "held_back_changes", "kept_copies", "last_check_error"))):
                raise ValueError("组合包刷新受阻，请检查本地改动和部署副本。")

    def change(self, op, uids, agents, *, dry=False):
        if op not in ("deploy", "undeploy") or not agents or not uids:
            raise ValueError("无效的部署动作。")
        args = ["skills", op]
        for key in agents:
            args += ["--agent", self._id(key)]
        if op == "undeploy":
            args.append("--shared")
        if dry:
            args.append("--dry-run")
        result = self._run(*args, *(self._id(uid) for uid in uids))
        if (not result.get("ok") or result.get("dry_run") is not dry or result.get("preserved")
                or result.get("action") != op or result.get("skill_count") != len(uids)
                or set(result.get("agents", [])) != set(agents)):
            raise ValueError("Skills Manager 返回的部署范围与预览不一致。")
