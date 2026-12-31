"""Find candidate sources without reading reports, command history, caches of past decisions or credentials."""
from collections import Counter, defaultdict
import http.client
import json
import os
from pathlib import Path
import re
from urllib.parse import urlencode

from .files import github, text

_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)(?:/(?:tree|blob)/([\w.-]+)/([\w./+-]+))?", re.ASCII)
_NAME = re.compile(r"[\w.+-]{1,128}", re.ASCII)
_LIMIT = 4 * 1024 * 1024


def _json(path, warnings):
    try:
        data = json.loads(text(path, _LIMIT))
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        pass
    warnings.append(f"{path.name} 不可读或格式无效，已跳过。")
    return {}


def _candidate(repo, path, kind, evidence, branch="", revision=""):
    return dict(repo=repo, path=path, kind=kind, branch=branch or "",
                revision=revision or "", evidence=evidence)


def public_repos(name):
    """Last resort, explicit opt-in. No redirects, credentials, files or free-form text."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,79}", name):
        return []
    query = urlencode({"q": name + " in:name", "per_page": 10})
    conn = http.client.HTTPSConnection("api.github.com", timeout=8)
    try:
        conn.request("GET", "/search/repositories?" + query,
                     headers={"Accept": "application/vnd.github+json", "User-Agent": "skill-engine-local"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("repository search unavailable")
        data = json.loads(response.read(512 * 1024))
    finally:
        conn.close()
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("invalid repository search response")
    matches = []
    for entry in data["items"][:10]:
        if not isinstance(entry, dict) or entry.get("private") is not False or entry.get("fork") is not False:
            continue
        repo = github(entry.get("full_name"))
        if repo and repo.split("/")[-1].casefold() == name.casefold() and repo not in matches:
            matches.append(repo)
    return matches[:3]


def search_missing(row, warnings):
    try:
        return [_candidate(repo, "", "search", "公开同名仓库，仍需核对主文件和原始来源")
                for repo in public_repos(row["name"])]
    except (http.client.HTTPException, OSError, ValueError, RecursionError):
        warnings.append("公开仓库检索失败或受到限流，无法据此判断上游是否已删除。")
        return []


def _read_lock(file, warnings):
    group = _json(file, warnings).get("skills", {})
    if not isinstance(group, dict):
        warnings.append(f"{file.name} 的 skills 格式无效。")
        return
    for name, item in group.items():
        if not isinstance(item, dict) or item.get("sourceType", "github") not in ("github", "git"):
            continue
        raw = item.get("skillPath")
        repo = github(item.get("source")) or github(item.get("sourceUrl"))
        if not repo or not isinstance(raw, str) or not re.fullmatch(r"(?:[\w.+-]+/)*SKILL\.md", raw):
            continue
        if ".." in raw or "." in raw.split("/"):
            continue
        branch = item.get("branch") or ""
        rev = item.get("commit") or ""
        if not isinstance(branch, str) or not re.fullmatch(r"[\w./+-]{0,160}", branch):
            continue
        if not isinstance(rev, str) or not re.fullmatch("[a-f0-9]{7,64}", rev):
            rev = ""
        yield name.casefold(), _candidate(repo, raw.rpartition("/")[0], "lock",
                                          f"{file.name} 记录的原始安装路径", branch, rev)


def _origin(repo):
    # Only the origin remote is relevant. Never follow gitdir/include directives.
    try:
        if (repo / ".git").is_symlink():
            return ""
        data = text(repo / ".git/config", 128 * 1024)
    except (ValueError, OSError):
        return ""
    active = False
    for line in data.splitlines():
        line = line.strip()
        if line.startswith("["):
            active = line.lower() == '[remote "origin"]'
        key, sep, value = line.partition("=")
        if active and sep and key.strip().lower() == "url":
            return github(value.strip())
    return ""


def _plugin_evidence(home, warnings):
    """Restrict local inspection to known plugin containers, without executing git or plugin code."""
    locations, namespaces = defaultdict(list), defaultdict(set)
    market = home / ".claude/plugins/marketplaces"
    bases = [home / ".codex/vendor_imports/skills"]
    if market.is_dir() and market.resolve() == market:
        bases += sorted(market.iterdir())[:128]
    remaining = 12000
    for root in bases:
        if not root.is_dir() or root.resolve() != root:
            continue
        manifest = root / ".claude-plugin/marketplace.json"
        if manifest.parent.resolve() == manifest.parent:
            sources = _json(manifest, warnings).get("plugins", [])
            for obj in sources[:1024] if isinstance(sources, list) else []:
                if not isinstance(obj, dict) or not isinstance(obj.get("source"), dict):
                    continue
                source, name = obj["source"], obj.get("name")
                repo = github(source.get("url")) or github(source.get("repo"))
                if repo and isinstance(name, str) and _NAME.fullmatch(name):
                    namespaces[name.casefold()].add(repo)
        repo = _origin(root)
        if not repo:
            continue
        pending = [root]
        while pending:
            path = pending.pop()
            if path.resolve() != path:
                continue
            if remaining <= 0:
                warnings.append("插件市场目录扫描达到上限，线索可能不完整。")
                return locations, namespaces
            remaining -= 1
            doc = path / "SKILL.md"
            if doc.is_file() and not doc.is_symlink():
                folder = path.relative_to(root).as_posix() if path != root else ""
                locations[path.name.casefold()].append(_candidate(
                    repo, folder, "checkout", "本机插件仓库 origin 和同名目录，需核对版本"))
                continue
            if len(path.relative_to(root).parts) < 6:
                with os.scandir(path) as entries:
                    pending.extend(sorted(Path(x.path) for x in entries
                                          if x.name not in {".git", "node_modules", "vendor", "__pycache__"}
                                          and x.is_dir(follow_symlinks=False)))
    return locations, namespaces


def _words(name):
    return set(re.findall(r"[a-z0-9]{3,}", re.sub("([a-z])([A-Z])", r"\1 \2", name).lower())) - {
        "skill", "skills", "example", "docs", "readme", "agent", "github", "main", "code", "user", "repo"}


def _mentions(row, namespaces):
    """First-party hints only: a documentation link alone is not an installation record."""
    name, guide = row["name"], row["guide"]
    if not _NAME.fullmatch(name):
        return
    for repo, branch, folder in _URL.findall(row.get("sync", "")):
        if folder and github(repo):
            yield _candidate(github(repo), folder.removesuffix("/SKILL.md").rstrip("/"), "sync",
                             "SYNC.md 标出的源路径", branch)
    head = re.match(r"\A\ufeff?---\s*\n(.{0,8192}?)\n---(?:\n|$)", guide, re.S)
    if head:
        for source in re.findall(r"""(?m)^\s*(?:repository|repo|source|homepage):\s*['"]?([^\s'"]+)""", head[1]):
            if repo := github(source):
                yield _candidate(repo, "skills/" + name, "mention", "元数据声明项目地址，需核实技能目录")
    for namespace, repos in namespaces.items():
        if re.search(r"(?<![\w.-])" + re.escape(namespace) + r":[\w.-]+", guide, re.I):
            for repo in sorted(repos):
                yield _candidate(repo, "skills/" + name, "namespace", "正文中的插件标识与市场清单吻合，目录待验证")
    for match in _URL.finditer(guide):
        slug, branch, target = match.groups()
        repo = github(slug.rstrip("."))
        if not repo:
            continue
        label = repo.split("/")[1]
        if target and target.rstrip("/").removesuffix("/SKILL.md").split("/")[-1] == name:
            yield _candidate(repo, target.rstrip("/").removesuffix("/SKILL.md"), "mention",
                             "正文引用同名技能路径", branch)
        elif _words(name) & _words(label) or (
                len(label) >= 3 and re.search(r"^#\s+" + re.escape(label) + r"\b", guide, re.I | re.M)):
            yield _candidate(repo, "skills/" + name, "mention",
                             f"主指南第 {guide.count(chr(10), 0, match.start())+1} 行有相关项目链接，来源尚未证实")


def _unique(options):
    seen = set()
    result = []
    for option in options:
        key = (option["repo"].lower(), option["path"], option["branch"])
        if key not in seen:
            seen.add(key)
            result.append(option)
    return result


def candidates(rows, *, evidence_home=None, locks=(), warnings=None):
    """Return independent signals. Do not turn a popular repository into an implicit default."""
    warnings = [] if warnings is None else warnings
    files = list(locks)
    locations, namespaces = {}, {}
    if evidence_home:
        home = Path(evidence_home).expanduser().resolve(strict=True)
        files += [home / "skills-lock.json"]
        if (home / ".agents").resolve() == home / ".agents":
            files.append(home / ".agents/.skill-lock.json")
        try:
            locations, namespaces = _plugin_evidence(home, warnings)
        except (OSError, RuntimeError):
            warnings.append("部分插件市场目录无法访问，未推断其来源。")
    installs = defaultdict(list)
    for file in files:
        for name, option in _read_lock(Path(file), warnings):
            installs[name].append(option)
    output = {}
    names = Counter(row["name"].casefold() for row in rows)
    families = defaultdict(set)
    for row in rows:
        name = row["name"].casefold()
        if row["source_type"] == "git":
            options = [_candidate(row["repo"], row["path"], "bound", "Skills Manager 已绑定",
                                  row["branch"], row["revision"])] if row["repo"] else []
        elif not row["readable"] or row["source_type"] == "local":
            options = []
        else:
            hints = list(_mentions(row, namespaces)) if not installs[name] else []
            options = (installs[name] or [item for item in hints if item["kind"] == "sync"]
                       or locations.get(name) or hints)
        if names[name] > 1 and row["source_type"] != "git":
            options = [dict(item, ambiguous=True, evidence=item["evidence"] + "，本地同名登记有多项")
                       for item in options]
        output[row["id"]] = _unique(options)
        prefix = name.partition("-")[0]
        for opt in output[row["id"]]:
            if opt["kind"] in {"mention", "namespace"} and prefix in _words(opt["repo"].split("/")[1]):
                families[prefix].add(opt["repo"])
    for row in rows:
        if output[row["id"]] or not row["readable"] or row["source_type"] != "import":
            continue
        name = row["name"]
        repos = families[name.casefold().partition("-")[0]]
        if len(repos) == 1 and _NAME.fullmatch(name):
            output[row["id"]] = [_candidate(next(iter(repos)), "skills/" + name, "family",
                                            "仅同系列指南提及此仓库，需独立核实")]
    return output


def confidence(options, result):
    """Confidence in the *candidate*, not permission to replace files."""
    if result.get("status") not in {"matched", "moved"}:
        return "unverified"
    if not result.get("discovered") and any(
            x["kind"] in {"bound", "lock"} and not x.get("ambiguous") for x in options):
        return "confirmed"
    if result.get("tree_equal"):
        return "high"
    return "candidate"
