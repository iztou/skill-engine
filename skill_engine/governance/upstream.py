"""Verify Git candidate identities and explain retired skill paths without changing installations."""
import hashlib
from itertools import chain
import re
import tempfile

from .dependencies import host_requirements
from .git_history import GitError, RepositoryPool


_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")
_PATH = re.compile(r"[\w.][\w./+-]{0,400}")
_REASONS = {
    "deprecated": "提交说明提到弃用或替代。",
    "generic": "提交说明提到通用提示或模型已有能力，未评测本机替代效果。",
    "vendor": "提交说明提到外部镜像，需另查原仓库。",
    "example": "提交说明涉及示例调整。",
    "deleted": "仅确认原路径删除，未证实维护者废弃这项能力。",
}


def _safe(value, *, branch=False):
    if not isinstance(value, str):
        return False
    return not value or (_PATH.fullmatch(value) and ".." not in value and
                         all(p and p != "." and not (branch and (p.startswith(".") or p.endswith(".lock")))
                             for p in value.split("/")))


def _declared(text):
    lines = text.lstrip("\ufeff").splitlines()[:100]
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.fullmatch(r"""name:\s*['"]?([\w.:-]+)['"]?\s*(?:#.*)?""", line)
        if match:
            return match[1]
    return ""


def _result(status, message, repo="", path="", revision="", **extra):
    return dict(status=status, repo=repo, path=path, revision=revision, evidence=[message], **extra)


def _file(folder):
    return f"{folder}/SKILL.md" if folder else "SKILL.md"


def _without_description(guide):
    """Ignore a one-line YAML description only. Preserve all other constraints."""
    if not guide.startswith("---\n"):
        return guide
    head, sep, body = guide[4:].partition("\n---\n")
    if not sep:
        return guide
    return "\n".join(line for line in head.splitlines() if not line.startswith("description:")) + sep + body


def _binding(tree, row, repo, path):
    filename = _file(path)
    text = tree.text(tree.files[filename])
    name = _declared(text)
    expected = _declared(row.get("guide", "")) or row["name"]
    if not name or name != expected:
        return _result("conflict", f"{filename} 声明名称与本地不符或无法核实。", repo, path, tree.rev)
    guide_equal = row.get("guide") == text
    prefix = f"{path}/" if path else ""
    local = set(row.get("assets", []))
    blobs = row.get("blobs") or {}
    remote = {p[len(prefix):]: oid for p, oid in tree.files.items() if p.startswith(prefix)}
    absent = sorted(local - remote.keys())
    added = sorted(remote.keys() - local)
    changed = sorted(p for p in remote.keys() & blobs.keys() if remote[p] != blobs[p])
    special = any(p.startswith(prefix) for p in tree.special)
    upstream_executables = {p[len(prefix):] for p in tree.executables if p.startswith(prefix)}
    modes = sorted((set(row.get("executables", [])) ^ upstream_executables) & local & remote.keys())
    equal = (not special and not modes and row.get("hash", True) and guide_equal and bool(blobs)
             and blobs.keys() == local and blobs == remote)
    same = "一致" if guide_equal else "有差异"
    result = _result("matched", f"{filename} 声明名称 {name} 一致，主文件{same}，提交 {tree.rev[:12]}。",
                     repo, path, tree.rev, guide_equal=guide_equal, declared_name=name,
                     missing_assets=absent[:256], added_assets=added[:256], changed_assets=changed[:256],
                     tree_equal=bool(equal), special_files=special, branch=tree.branch,
                     mode_changes=modes[:256])
    if absent:
        result["evidence"].append(f"当前上游目录缺少 {len(absent)} 个本地文件，覆盖前需复核。")
    if added or changed:
        result["evidence"].append(f"上游新增 {len(added)} 项，已核实内容变化 {len(changed)} 项。")
    if modes:
        result["evidence"].append(f"发现 {len(modes)} 个同名文件的执行权限变化。")
    if special:
        result["evidence"].append("上游含链接或子模块，常规文件比较不能覆盖整个目录。")
    if not guide_equal:
        requirements = host_requirements(text) - host_requirements(row.get("guide", ""))
        if requirements:
            result["host_requirements"] = sorted(requirements)[:32]
            result["evidence"].append(f"上游指南新增 {len(requirements)} 项包外引用，需确认宿主环境。")
    return result


def _discover(row, trees):
    """A shared directory and declared name identify a hint, never a proven install source."""
    if not row.get("readable", True) or _declared(row.get("guide", "")) != row["name"]:
        return None
    matches = []
    locations = []
    for tree in trees:
        if isinstance(tree, GitError):
            continue
        try:
            for filename in tree.locations.get(row["name"], ()):
                path = filename.rpartition("/")[0]
                if not _safe(path):
                    continue
                item = _binding(tree, row, tree.repo, path)
                if item["status"] == "matched":
                    item["discovered"] = True
                    item["evidence"].insert(0, "由 Git 树反查同目录名、同声明名。仅为候选，不能证明原始安装来源。")
                    matches.append(item)
                    locations.append((tree, filename))
                    if len(matches) > 8:
                        return _result("conflict", "同名入口超过八个，请缩小范围。", history=matches, discovered=True)
        except GitError as error:
            return _result("unreachable", str(error), tree.repo, error_kind=error.kind, history=matches)
    if len(matches) > 1:
        try:
            exact = [i for i, (tree, filename) in enumerate(locations)
                     if tree.has_version(filename, row.get("blobs", {}).get("SKILL.md"))]
        except GitError:
            exact = []
        if len(exact) == 1:
            result = matches.pop(exact[0])
            result.update(history=matches, historical_guide=True)
            result["evidence"].append("仅此目录在已核验的历史中出现过本地主文件的 Git 对象，保留其他候选供核对。")
            return result
        return _result("conflict", "发现多个同名候选目录，无法确定原始来源。",
                       history=matches, discovered=True)
    return matches[0] if matches else None


def _vendor(tree, parent, row, path):
    """Parse a narrow source mapping; never import, run or interpolate vendor code."""
    sync = (row.get("sync") or "")[:16384]
    hit = re.search(r"vendor/([\w.-]+)/([\w./-]+)", sync)
    if not hit:
        obj = tree.file_at(parent, path + "/SYNC.md")
        if obj:
            hit = re.search(r"vendor/([\w.-]+)/([\w./-]+)", tree.text(obj))
    if not hit or not _safe(hit[2]) or hit[2].split("/")[-1] not in (row["name"], path.split("/")[-1]):
        return None
    obj = tree.file_at(parent, "meta.ts")
    if not obj:
        return None
    meta = tree.text(obj)
    entries = re.findall(r"""(?m)^\s*['"]?""" + re.escape(hit[1]) +
                         r"""['"]?\s*:\s*\{[^{}]{0,1024}?\bsource\s*:\s*['"]https://github\.com/([\w.-]+/[\w.-]+)['"]""", meta)
    if len(set(entries)) != 1:
        return None
    return dict(repo=entries[0].removesuffix(".git"), path=hit[2], kind="vendor")


def _merge(tree, name, old, changes):
    """A new routed topic must exist in the same change that removed the old guide."""
    results = []
    for filename, change in changes.items():
        folder, separator, leaf = ("/" + filename).rpartition("/references/")
        if change != "A" or not separator or filename not in tree.files:
            continue
        folder = folder.lstrip("/")
        if not _safe(folder):
            continue
        main = _file(folder)
        if main not in tree.files or changes.get(main) not in ("M", "A"):
            continue
        if folder and old and folder.rpartition("/")[0] != old.rpartition("/")[0]:
            continue
        router = tree.text(tree.files[main])
        entry = _declared(router)
        topic = name.removeprefix(entry + "-")
        if entry and leaf in (topic + ".md", name + ".md") and ("references/" + leaf) in router:
            results.append((folder, filename))
    return results


def _material_transfer(tree, row, target, reference):
    """Compare regular files using committed object IDs only, never a checkout or a new blob fetch."""
    prefix = target + "/" if target else ""
    blobs = row.get("blobs") or {}
    modes = set(row.get("executables", []))
    remote = tree.files[reference]
    empty = hashlib.new("sha1" if len(remote) == 40 else "sha256",
                        b"blob 0\0", usedforsecurity=False).hexdigest()

    def usable(blob):
        return (isinstance(blob, str) and len(blob) == len(remote) and
                re.fullmatch("[a-f0-9]+", blob) and blob.strip("0"))

    def status():
        if remote == empty:
            return "empty"
        local = blobs.get("SKILL.md")
        if not usable(local) or ("SKILL.md" in modes) != (reference in tree.executables):
            return "unknown"
        return "identical" if local == remote else "changed"

    transfer = dict(reference_status=status(), identical=[], changed=[], missing=[], unknown=[], total=0)
    # A root-level router must not inherit matching documents from adjacent nested skills.
    destinations = set()
    names, special = set(), set()
    for path in chain(tree.files, tree.special):
        if not path.startswith(prefix) or path == _file(target):
            continue
        rel = path[len(prefix):]
        if not _safe(rel) or rel.count("/") > 12:
            special.add(rel.rpartition("/")[2])
            continue
        parts = rel.split("/")
        if any(prefix + "/".join(parts[:i]) + "/SKILL.md" in tree.files for i in range(1, len(parts))):
            continue
        if path in tree.special:
            special.add(parts[-1])
            continue
        names.add(parts[-1])
        destinations.add((tree.files[path], path in tree.executables))

    def classify(path):
        blob = blobs.get(path)
        if not usable(blob):
            return "unknown"
        mode = path in modes
        if (blob, mode) in destinations:
            return "identical"
        leaf = path.split("/")[-1]
        if (blob, not mode) in destinations or leaf in special:
            return "unknown"
        return "changed" if leaf in names else "missing"

    for path in row.get("assets", []):
        if path == "SKILL.md":
            continue
        transfer["total"] += 1
        if not path or not _safe(path):
            path, kind = "<无法核验的附件路径>", "unknown"
        else:
            kind = classify(path)
        if len(transfer[kind]) < 256:
            transfer[kind].append(path)
        else:
            transfer["truncated"] = True
    for kind in ("identical", "changed", "missing", "unknown"):
        transfer[kind].sort()
    return transfer


def _moved(target, previous, explanation):
    result = dict(target, status="moved", history=[previous])
    result["evidence"] = [explanation, *target["evidence"]]
    return result


def _check(pool, row, candidate, *, follow=True):
    if not isinstance(candidate, dict):
        return _result("unknown", "候选来源格式无效。")
    repo = candidate.get("repo") or ""
    path = candidate.get("path") or ""
    branch = candidate.get("branch") or ""
    if not (isinstance(repo, str) and _REPO.fullmatch(repo) and ".." not in repo and not repo.endswith("/.") and
            _safe(path) and _safe(branch, branch=True)):
        return _result("unknown", "上游地址、分支或子路径不合法，已跳过。")
    try:
        tree = pool.get(repo, branch)
        if tree is None:
            return _result("unknown", "缺少指定仓库的本地克隆，未启用联网核验。", repo, path)
        filename = _file(path)
        if candidate.get("kind") == "search" and filename in tree.files:
            found = _binding(tree, row, repo, path)
            found["discovered"] = True
            return found
        if candidate.get("kind") in ("mention", "namespace", "family", "search"):
            result = _discover(row, [tree])
            if result:
                return result
            return _result("unknown", "未找到目录名与技能声明都匹配的入口。", repo, path, tree.rev)
        if filename in tree.files:
            return _binding(tree, row, repo, path)
        removal = tree.deletion(filename)
        if not removal:
            return _result("missing", f"{filename} 不存在，已检查的历史不能证明删除原因。", repo, path, tree.rev)
        commit, parent, changes = removal
        original = tree.file_at(parent, filename)
        if not original:
            return _result("unknown", "删除前的路径不是常规指南，无法核实身份。", repo, path, tree.rev)
        local_name = _declared(row.get("guide", ""))
        previous_guide = tree.text(original)
        prior_name = _declared(previous_guide)
        if not local_name or not prior_name:
            return _result("unknown", "本地或历史指南缺少名称，不能确定移除对象。", repo, path, tree.rev)
        if local_name != prior_name:
            return _result("conflict", "删除前的指南名称与本地不一致。", repo, path, tree.rev)
        reason = tree.messages[commit]
        local = row["guide"]
        prior_equal = previous_guide == local
        historical = prior_equal or tree.has_version(filename, row.get("blobs", {}).get("SKILL.md"))
        desc = not prior_equal and _without_description(previous_guide) == _without_description(local)
        comparison = dict(prior_equal=prior_equal, historical_guide=historical, description_only=desc)
        if row.get("hash") and row.get("blobs"):
            diff = tree.folder_diff(parent, path, row["blobs"], row.get("executables", []))
            comparison.update(prior_tree_equal=not diff, prior_differences=diff[:256])
        old = _result("removed", f"提交 {commit[:12]} 删除了 {filename}。{_REASONS[reason]}",
                      repo, path, tree.rev, commit=commit, branch=branch, removal_reason=reason, **comparison)
        check = ("本地主文件与撤下前一版一致。" if prior_equal else
                 "本地主文件匹配更早的历史版本。" if historical else
                 "与撤下前版本只差触发描述，需核对适用范围。" if desc else
                 "未证实本地内容和历史版本一致，需保留本地差异。")
        old["evidence"].append(check)
        # A move must retain the logical identity, even if the containing directory changes.
        alternatives = [f for f, oid in tree.files.items() if f != filename and f.split("/")[-1] == "SKILL.md"
                        and _safe(f.rpartition("/")[0])
                        and (oid == original or changes.get(f) == "A")]
        if len(alternatives) > 32:
            return _result("conflict", "同次变动涉及过多新入口，需人工确认迁移。", repo, path, tree.rev, history=[old])
        options = [_binding(tree, row, repo, f.rpartition("/")[0]) for f in alternatives]
        matches = [x for x in options if x["status"] == "matched"]
        merged = _merge(tree, row["name"], path, changes)
        if len(matches) + len(merged) > 1:
            return _result("conflict", "发现多个迁移或合并目标，需复核。", repo, path, tree.rev, history=[old])
        if matches:
            return _moved(matches[0], old, f"{commit[:12]} 后发现同名独立入口。")
        if merged:
            target, reference = merged[0]
            return _result("merged", f"{commit[:12]} 删除旧入口并新增 {reference}，"
                           f"当前 {_file(target)} 仍引用该资料。{check}", repo, path, tree.rev,
                           merged_into=target, reference=reference, commit=commit, branch=branch,
                           material_transfer=_material_transfer(tree, row, target, reference),
                           **comparison)
        if follow:
            vendor = _vendor(tree, parent, row, path)
            if vendor:
                target = _check(pool, row, vendor, follow=False)
                if target["status"] == "matched":
                    return _moved(target, old, f"{commit[:12]} 前的 meta.ts 和 SYNC.md 指向原作者仓库。")
                old["history"] = [target]
                old["evidence"].append(f"原作者候选 {target['repo']} 仍待核验。")
        return old
    except GitError as error:
        return _result("unreachable", str(error), repo, path, error_kind=error.kind)


def _select(results):
    if not results:
        return _result("unknown", "没有可核验的候选地址。")
    positives = [x for x in results if x["status"] in ("matched", "moved")]
    if len({(x["repo"].lower(), x["path"], x["revision"]) for x in positives}) > 1:
        return _result("conflict", "多个仓库或路径均有同名技能，不能自动选择。", history=results)
    order = ("conflict", "moved", "matched", "merged", "removed", "missing", "unreachable", "unknown")
    best = min(results, key=lambda x: order.index(x["status"]))
    if len(results) > 1:
        best.setdefault("history", []).extend(x for x in results if x is not best)
    return best


def verify(rows, repositories, *, online=False, progress=None, search=None):
    """Read optional local Git clones first, with HTTPS GitHub lookup only on explicit opt-in."""
    report = {}
    with tempfile.TemporaryDirectory(prefix="skill-upstream-") as temp:
        pool = RepositoryPool(temp, repositories, online, progress)
        for row in rows:
            candidates = row.get("candidates") or []
            if len(candidates) > 8:
                report[row["id"]] = _result("conflict", "候选来源超过八项，需缩小范围。")
            else:
                report[row["id"]] = _select([_check(pool, row, x) for x in candidates])
        pending = []
        for row in rows:
            if not row.get("candidates") and row.get("source_type") == "import":
                item = _discover(row, pool.trees.values())
                if item:
                    report[row["id"]] = item
                elif row.get("readable") and _declared(row["guide"]) == row["name"]:
                    pending.append(row)
        if online and search:
            for row in pending[:5]:
                options = search(row)
                if options:
                    row["candidates"].extend(options)
                    report[row["id"]] = _select([_check(pool, row, x) for x in options])
    return report
