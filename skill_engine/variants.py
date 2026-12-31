"""Explicit, per-request implementation selection. Never execute a discovered tool."""
import hashlib
from importlib.machinery import PathFinder
import os
from pathlib import Path
import re
import shutil

from .retrieval import formatting_only, norm, positive_request, profile, text_only

CAPABILITY = re.compile(r"[a-z0-9][a-z0-9_.+-]{0,63}")
VARIANT_KEYS = {"dynamic", "label", "hosts", "intents", "requires", "tasks", "guide_sha256"}
VERSION_KEYS = {"snapshot", "rejected_sha256", "source_disabled", "generation"}
# Do not look up executable names supplied by a caller or an untrusted guide.
BINARIES = {"agent-browser", "browser-use", "wecom-cli", "tmeet", "libreoffice", "pandoc", "node"}


def validate_caps(values):
    if (not isinstance(values, list) or len(values) > 64 or
            not all(isinstance(value, str) and CAPABILITY.fullmatch(value) for value in values)):
        raise ValueError("expected a list of capability identifiers")
    return set(values)


def available(reported):
    if reported is not None:
        return validate_caps(reported)
    explicit = os.environ.get("SKILL_ENGINE_CAPABILITIES", "")
    result = validate_caps([c.strip() for c in explicit.split(",") if c.strip()])
    result.update(key for key in BINARIES if shutil.which(key))
    for key in ("openpyxl", "docx", "pptx"):
        if PathFinder.find_spec(key) is not None:
            result.add(key)
    return result


def registration(row):
    if not (VARIANT_KEYS | VERSION_KEYS).intersection(row):
        return None
    if (not VARIANT_KEYS.issubset(row) or row["dynamic"] is not True
            or row["kind"] != "external" or row["path"] != row["root"]
            or len(row.get("agents", [])) != 1
            or not isinstance(row["guide_sha256"], str)
            or not re.fullmatch("[a-f0-9]{64}", row["guide_sha256"])
            or not isinstance(row["label"], str) or not 1 <= len(row["label"]) <= 100):
        raise ValueError("invalid implementation registration")
    for key in ("hosts", "intents", "requires", "tasks"):
        if (not isinstance(row[key], list) or len(row[key]) > 80 or
                any(not isinstance(v, str) or not v.strip() or len(v) > 120 for v in row[key])):
            raise ValueError("invalid implementation conditions")
    validate_caps(row["requires"])
    for k in ("snapshot", "source_disabled"):
        if k in row and type(row[k]) is not bool:
            raise ValueError("invalid version option")
    for k in ("generation", "rejected_sha256"):
        if k in row and (not isinstance(row[k], str) or not re.fullmatch("[a-f0-9]{64}", row[k])):
            raise ValueError("invalid version fingerprint")
    return dict(label=row["label"], agents=row["hosts"], intents=row["intents"],
                requires=row["requires"], tasks=row["tasks"], fingerprint=row["guide_sha256"],
                **{k:row[k] for k in VERSION_KEYS if k in row})


def checked_text(path, fingerprint=""):
    from .recommendations import small_file
    text = small_file(path / "SKILL.md")
    header = text.replace("\r\n", "\n").partition("\n---\n")[0]
    if re.search(r"""(?im)^disable-model-invocation\s*:[ \t]*['"]?(true|yes|on|1)\b""", header):
        raise ValueError("manual invocation only")
    if fingerprint and hashlib.sha256(text.encode()).hexdigest() != fingerprint:
        raise ValueError("implementation changed")
    return text


def discover(items, stats):
    """Annotate unresolved groups only. A profile never confers read permission."""
    from .variant_rules import profile
    from .source_registry import ERRORS
    seen = set()
    stats.update(dynamic_groups=0, dynamic_sources=0)
    for item in items:
        decision = item.get("decision", {})
        if item["status"] != "review" or decision.get("rule") != "content_review":
            continue
        name = norm(item["name"])
        if name in seen:
            continue
        seen.add(name)
        usable = []
        for opt in decision["options"]:
            if not opt.get("id") or opt["profile"]["scripts"] is None:
                continue
            path = Path(opt["path"])
            try:
                text = checked_text(path)
                rule = profile(name, path, opt["provider"], text)
            except ERRORS:
                continue
            if rule:
                usable.append((opt, rule))
        keys = {tuple(tuple(sorted(map(norm, r[k]))) for k in ("agents", "intents", "requires"))
                for _, r in usable}
        if len(usable) < 2 or len(keys) != len(usable):
            continue
        decision["dynamic"] = True
        stats["dynamic_groups"] += 1
        stats["dynamic_sources"] += len(usable)
        for opt, rule in usable:
            opt["variant"] = rule


def register(row, variant):
    from .variant_rules import TASKS
    text = checked_text(Path(row["path"]))
    row.update(dynamic=True, hosts=variant["agents"], intents=variant["intents"],
               label=variant["label"], requires=variant["requires"],
               tasks=TASKS.get(norm(row["name"]), []),
               guide_sha256=hashlib.sha256(text.encode()).hexdigest())
    return row


def mentions(text, phrase):
    phrase = norm(phrase)
    if phrase.isascii():
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text))
    return phrase in text or "".join(phrase.split()) in "".join(text.split())


_TOOL_DOCUMENT = re.compile(
    r"(?:(?:^|[,\s])(?:use|using|via|in|with|on)\b|(?:用|在|通过|使用))"
    r"[^,;。!?\n]{1,65}?(?:docx|pptx|xlsx|pdf|文档|幻灯片|表格|document|spreadsheet|slides?)"
)
_DOCUMENT_TOPIC = re.compile(
    r"(?:\s*(?:[,;。]\s*)?(?:正文|题目|标题|主题|内容|列(?:出|举)|比较|对比|讨论|介绍|提到|写上|关于)|"
    r"\b(?:about|titled|on the subject of|comparing|describing|listing|discussing|mentioning|"
    r"that (?:lists?|compares?|covers?|mentions?))\b)"
)


def implementation_scope(q):
    """A provider in the document's subject cannot supply a requested host capability."""
    if profile() == "next" and (doc := _TOOL_DOCUMENT.search(q)):
        topic = _DOCUMENT_TOPIC.search(q, doc.end(), doc.end()+30)
        if topic and not re.search(r"另外|还要|另用|分别|各自|另一份|\b(?:also|separately|both|another)\b",
                                   q[topic.end():]):
            return q[:topic.start()].rstrip()
    return q


# These subjects are shared by many products. Unlike implementation
# aliases they cannot identify a version, partition a request or grant it.
_SUBJECTS = {
    "zcode": r"(?:测试|本地|插件)市场|市场目录|\b(?:(?:local|test|plugin) )?marketplace\b",
    "qoder": r"压缩包|压缩档|套层|\b(?:zip|archive|interactive mcp app)\b",
    "deepseek": r"主说明文件|终端.{0,12}(?:激活|启用)|\b(?:plugin\.md|tui|activation notes)\b",
    "workbuddy": r"连接器|命令行工具|\b(?:connectors?|cli tools?)\b",
    "qwenwork": r"中英文?|双语|专家(?:套件|插件|角色)|技能卡片|\b(?:bilingual|expert plugin|skill card|displaynamecn)\b",
    "warp": r"基准|试跑|新旧对照|对照实验|命中率|耗时|\b(?:benchmarks?|evals?|baseline|iterations?)\b",
    "soloent": r"项目级|(?:工作区|技能目录|主说明文件|skill\.md).{0,10}(?:位置|目录|路径)|"
               r"\b(?:workspace|project)[ -](?:level|local|scoped?)\b|\b(?:location|path) of (?:the )?skill\.md\b",
    "opendesign": r"设计令牌|现有组件|沿用.{0,8}规范|\b(?:design tokens?|existing components?)\b",
    "claude": r"品牌|美学|视觉(?:方向|识别)|用色方案|配色方案|"
              r"\b(?:art direction|branding|brand|aesthetic|visual identity|colou?r palette)\b",
    "clacky": r"动画|动效|生产级|\b(?:animations?|motion|react|production.grade)\b",
}


def _menu_preference(entries, offered, q):
    """Move relevant options above the display cutoff. Resolve no ties here."""
    subjects = {key for key, pattern in _SUBJECTS.items() if re.search(pattern, q)}
    return {i for i in offered if subjects.intersection(entries[i]["variant"]["intents"])}


def choose(entries, agent, query, capabilities=None, *, eligible=None):
    """Task fit precedes capability checks. Never substitute an unrelated available tool."""
    raw = norm(query)
    q = implementation_scope(positive_request(raw))
    caps = available(capabilities)
    candidates, hits, native, runnable, excluded = [], set(), set(), set(), set()
    aliases = excluded_aliases = set()
    if profile() == "next":
        from .intent import signals
        aliases = signals(q)
        if raw != q:
            excluded_aliases = signals(raw) - aliases
    for index, entry in enumerate(entries):
        rule = entry["variant"]
        matches = [t for t in rule["intents"] if t in aliases or mentions(q, t)]
        missing = sorted(set(rule["requires"]) - caps)
        reasons = []
        if matches:
            hits.add(index)
            reasons.append("任务匹配 " + "、".join(matches[:3]))
        if agent in rule["agents"]:
            native.add(index)
            reasons.append("适配 " + agent)
        if not matches and raw != q and any(t in excluded_aliases or mentions(raw, t) for t in rule["intents"]):
            excluded.add(index)
            reasons.append("任务已排除此用途")
        elif missing:
            reasons.append("缺少 " + "、".join(missing))
        else:
            runnable.add(index)
            if rule["requires"]:
                reasons.append("环境具备 " + "、".join(rule["requires"]))
        candidates.append(dict(label=rule["label"], provider=entry["provider"],
                               reason=" · ".join(reasons) or "没有明确偏好", selected=False))

    def result(status, reason, index=None):
        winner = {}
        if index is not None:
            winner = candidates[index]
            winner["selected"] = True
        return dict(status=status, reason=reason, label=winner.get("label", ""),
                    provider=winner.get("provider", ""), candidates=candidates)

    if not q or formatting_only(q) or text_only(q):
        return result("ambiguous", "没有可执行的正向任务")
    # With an unresolved joint match, filtering out the stale row would
    # silently offer its sibling. Separate outcomes are authorized separately
    # upstream and never flow through this branch together.
    if profile() == "next" and len(hits) > 1 and any(
        entries[i].get("unavailable") or i not in runnable for i in hits
    ):
        return dict(result("unavailable", "候选用途包含不可用的实现，不能自动替换"), failure="restricted_mix")
    # The agent submitting the task and the product it is building for
    # can differ. Keep host preference as an ordering signal when the
    # request has no explicit target and the native option itself can run.
    fallback = native - excluded or set(range(len(entries))) - excluded
    prefer_host = profile() == "next" and not hits and bool(native & runnable)
    if prefer_host:
        fallback = set(range(len(entries))) - excluded
    choices = hits or fallback
    valid = choices & runnable
    if eligible is not None:
        # This is a private allowlist for negotiated choices. A missing
        # requirement or unavailable implementation never offers a substitute.
        offered = valid
        if not hits and any(e.get("unavailable") for e in entries):
            offered = set()
        relevant = set()
        if profile() == "next" and not hits and len(offered) > 2:
            relevant = _menu_preference(entries, offered, q)
        order = sorted(offered, key=lambda i: (i not in relevant, prefer_host and i not in native, i))
        eligible.extend(i for i in order if not entries[i].get("unavailable"))
    if len(hits) > 1:
        return result("ambiguous", "任务命中多种用途，请明确本次使用的实现")
    # Do not treat an offline sibling as evidence for another variant.
    if not hits and any(e.get("unavailable") for e in entries):
        if profile() == "next":
            return dict(result("unavailable", "无法确认目标实现是否可用"), failure="unresolved_source")
        return result("ambiguous", "组内有待核对的实现，请明确本次用途")
    if hits:
        failure = entries[next(iter(hits))].get("unavailable")
        if failure:
            return dict(result("unavailable", "目标实现已隔离，请前往更新与恢复核对"), failure=failure)
    if not valid:
        return result("unavailable", "目标实现缺少运行能力，不切换到其他用途")
    if len(valid) != 1:
        return result("ambiguous", "可用实现不唯一，需明确任务或运行环境")
    index = next(iter(valid))
    # A lone implementation without requirements is not evidence of a user's intent.
    if not hits and not native and not entries[index]["variant"]["requires"]:
        return result("ambiguous", "没有足够的任务或环境依据")
    return result("selected", candidates[index]["reason"], index)
