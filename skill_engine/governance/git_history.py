"""Bounded Git plumbing for evidence. No checkout, user config, external diff, or implicit fetches."""
from functools import cached_property
from collections import defaultdict
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


class GitError(Exception):
    """Only fixed explanations are safe for the report, never raw Git diagnostics."""

    def __init__(self, message, kind="local"):
        super().__init__(message)
        self.kind = kind


def _git(cwd, *args, online=False, limit=12 << 20, timeout=12):
    env = dict(PATH=os.defpath + ":/opt/homebrew/bin:/usr/local/bin",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="https" if online else "", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    command = [
        "git", "--no-pager", "--no-replace-objects", "--literal-pathspecs",
        "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false",
        "-c", "credential.helper=", "-c", "http.followRedirects=false",
        "-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "protocol.version=2",
        *args,
    ]
    with tempfile.TemporaryFile() as output:
        try:
            subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           stdout=output, stderr=subprocess.DEVNULL, timeout=timeout, check=True)
        except subprocess.TimeoutExpired as exc:
            raise GitError("Git 操作超时，未能读取指定版本。", "timeout") from exc
        except subprocess.CalledProcessError as exc:
            if online:
                raise GitError("无法从公开 GitHub 仓库读取指定版本。", "network") from exc
            raise GitError("本地克隆的分支或 Git 对象不可读。") from exc
        except OSError as exc:
            raise GitError("本地 Git 命令不可用。") from exc
        if output.tell() > limit:
            raise GitError("仓库数据超出核验上限。")
        output.seek(0)
        return output.read()


def _clone(root, repo, branch):
    path = Path(tempfile.mkdtemp(dir=root))
    args = ["clone", "--quiet", "--bare", "--single-branch", "--no-tags", "--template=",
            "--depth=1600", "--filter=blob:none"]
    if branch:
        args.extend(["--branch", branch])
    _git(root, *args, "--", f"https://github.com/{repo}.git", str(path), online=True, timeout=65)
    return path


def _retry(operation, *args, **kwargs):
    """One retry for a failed public transfer. No retries for invalid input, timeouts or local Git errors."""
    try:
        return operation(*args, **kwargs)
    except GitError as error:
        if error.kind != "network":
            raise
        return operation(*args, **kwargs)


class Tree:
    def __init__(self, path, branch, temporary):
        self.path = Path(path).resolve()
        if not ((self.path / ".git").exists() or
                ((self.path / "HEAD").is_file() and (self.path / "objects").is_dir())):
            raise GitError("指定位置不是有效的本地 Git 仓库。")
        self.temporary = temporary
        self.branch = branch
        self.special = set()
        self.executables = set()
        self.blobs = {}
        self.diffs = {}
        self.previous = {}
        self.messages = {}
        ref = "refs/heads/" + branch if branch else "HEAD"
        self.rev = self.run("rev-parse", "--verify", ref + "^{commit}").decode("ascii").strip()
        if not re.fullmatch("[a-f0-9]{40,64}", self.rev):
            raise GitError("无法核实仓库提交。")

    def run(self, *args, **kw):
        return _git(self.path, *args, **kw)

    def _files(self, revision, *paths, executable=None, special=None):
        files = {}
        if revision == self.rev:
            executable, special = self.executables, self.special
        for line in self.run("ls-tree", "-r", "-z", revision, "--", *paths).split(b"\0"):
            if line:
                meta, path = line.split(b"\t", 1)
                mode, kind, oid = meta.split()
                if mode in (b"100644", b"100755") and kind == b"blob":
                    files[path.decode("utf-8", "replace")] = oid.decode("ascii")
                    if mode == b"100755" and executable is not None:
                        executable.add(path.decode("utf-8", "replace"))
                elif special is not None:
                    special.add(path.decode("utf-8", "replace"))
        return files

    def folder_diff(self, revision, folder, blobs, executable):
        modes, special = set(), set()
        tree = self._files(revision, *([folder] if folder else []), executable=modes, special=special)
        prefix = folder + "/" if folder else ""
        files = {p.removeprefix(prefix): oid for p, oid in tree.items()}
        changes = {p for p in files.keys() | blobs.keys() if files.get(p) != blobs.get(p)}
        changes.update({p.removeprefix(prefix) for p in modes} ^ set(executable))
        changes.update(p.removeprefix(prefix) for p in special)
        return sorted(changes)

    @cached_property
    def files(self):
        return self._files(self.rev)

    @cached_property
    def locations(self):
        result = defaultdict(list)
        for filename in self.files:
            parts = filename.split("/")
            if len(parts) > 1 and parts[-1] == "SKILL.md":
                result[parts[-2]].append(filename)
        return result

    def file_at(self, revision, path):
        if (revision, path) in self.previous:
            return self.previous[revision, path]
        return self._files(revision, path).get(path)

    def text(self, oid):
        if oid not in self.blobs:
            if len(self.blobs) >= 96:
                raise GitError("单仓库主文件读取数量超出上限。")
            # Only disposable clones may acquire missing objects. Batch likely guides.
            if self.temporary:
                self._prefetch(oid)
            size = int(self.run("cat-file", "-s", oid))
            if size > 256 * 1024:
                raise GitError("主文件过大，暂不自动核验。")
            self.blobs[oid] = self.run("cat-file", "blob", oid, limit=256 * 1024).decode("utf-8", "replace")
        return self.blobs[oid]

    def _prefetch(self, oid):
        try:
            self.run("cat-file", "-e", oid)
            return
        except GitError:
            pass
        ids = [oid]
        ids.extend(v for v in self.previous.values() if v not in self.blobs)
        if not self.blobs:
            ids.extend(v for k, v in self.files.items() if k.split("/")[-1] == "SKILL.md")
        _retry(self.run, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "--filter=blob:none",
               "--quiet", "--no-tags", "--no-recurse-submodules",
               "--no-write-fetch-head", "origin", *list(dict.fromkeys(ids))[:64],
               online=True, timeout=40)

    def has_version(self, filename, blob):
        """Search only tree metadata. No materialization of historical file contents."""
        if not re.fullmatch(r"[a-f0-9]{40,64}", blob or ""):
            return False
        if self.files.get(filename) == blob:
            return True
        changes = self.run("log", "--raw", "--format=", "--no-abbrev", "--no-renames",
                           "--no-show-signature", "--no-textconv", "--no-ext-diff",
                           "-n", "160", self.rev, "--", filename, limit=512 * 1024)
        return any(blob.encode() in line.split()[2:4] for line in changes.splitlines() if line.startswith(b":"))

    def deletion(self, path):
        header, _, note = self.run(
            "log", "--no-renames", "--no-show-signature", "--no-ext-diff",
            "--no-textconv", "--diff-filter=D", "-1", "--format=%H %P%x00%B",
            self.rev, "--", path, limit=256 * 1024).partition(b"\0")
        change = header.decode("ascii").split()
        if len(change) < 2:
            return None
        commit, parent = change[:2]
        if commit not in self.diffs:
            lines = self.run("diff-tree", "-r", "-z", "--no-renames", "--no-ext-diff",
                             "--no-textconv", "--name-status", parent, commit).split(b"\0")
            self.diffs[commit] = {name.decode("utf-8", "replace"): kind.decode("ascii")
                                  for kind, name in zip(lines[::2], lines[1::2])}
            self.messages[commit] = _reason(note[:4096].decode("utf-8", "replace").lower())
            # Batch old guides from the same deletion, so a collapsed family costs one fetch.
            paths = [p for p, kind in self.diffs[commit].items()
                     if kind == "D" and p.split("/")[-1] == "SKILL.md" and len(p) < 512]
            if paths:
                related = self._files(parent, *paths[:48])
                self.previous.update({(parent, p): oid for p, oid in related.items()})
        diff = self.diffs[commit]
        return (commit, parent, diff) if diff.get(path) == "D" else None


def _reason(note):
    """Coarse hints only, with no executable or user-visible commit text."""
    if re.search(r"\b(deprecate[ds]?|retire[ds]?|obsolete|superseded)\b|弃用|废弃", note):
        return "deprecated"
    if re.search(r"\b(vendored|mirrored|third.party) skills?\b|第三方镜像", note):
        return "vendor"
    if re.search(r"\bprompt[- ]dump\b|\bmodel[s]? (already|can already)\b", note):
        return "generic"
    if re.search(r"\b(example|demo|sample)s?\b|示例", note):
        return "example"
    return "deleted"


class RepositoryPool:
    """One pinned snapshot per repository + branch. External clones are always read-only."""
    def __init__(self, root, repositories, online, progress):
        self.root = root
        self.local = {key.lower(): value for key, value in repositories.items()}
        self.online = online
        self.progress = progress
        self.trees = {}
        self.expiry = time.monotonic() + 600

    def get(self, repo, branch):
        key = repo.lower(), branch
        if time.monotonic() > self.expiry:
            raise GitError("上游核验已达到时间上限。")
        if key not in self.trees:
            if len(self.trees) >= 32:
                raise GitError("本批次仓库数量已达上限。")
            local = self.local.get(key[0])
            if local is None and not self.online:
                return None
            if self.progress:
                self.progress(f"正在核对 {repo} 的{'本地提交' if local else '公开 Git 历史'}")
            try:
                path = local if local is not None else _retry(_clone, self.root, repo, branch)
                self.trees[key] = Tree(path, branch, local is None)
                self.trees[key].repo = repo
            except GitError as exc:
                self.trees[key] = GitError(str(exc), exc.kind)
            except (ValueError, OSError):
                self.trees[key] = GitError("无法读取 Git 仓库。")
        tree = self.trees[key]
        if isinstance(tree, GitError):
            raise GitError(str(tree), tree.kind)
        return tree
