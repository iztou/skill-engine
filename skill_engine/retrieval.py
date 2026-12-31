"""Offline bilingual query normalization and intent matching. No network or stored queries."""
import os
import re
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar

from . import rulebook

# Patterns in each clause are ANDed. Clauses for the same skill are alternatives.
RULES, HINTS, IGNORE = rulebook.intents(rulebook.load('intents'))


_PROFILE = ContextVar("routing_profile", default=None)


def profile():
    return _PROFILE.get() or os.environ.get("SKILL_ENGINE_PROFILE", "stable")


@contextmanager
def routing_profile(name):
    """Override only the current request, including nested calls in a shared server."""
    if name not in ("stable", "candidate", "next"):
        raise ValueError("unknown routing profile")
    token = _PROFILE.set(name)
    try:
        yield
    finally:
        _PROFILE.reset(token)


def experimental():
    return profile() in ("candidate", "next")


def norm(text):
    return unicodedata.normalize("NFKC", text).casefold().strip()


def terms(text):
    return set(re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", norm(text)))


def text_only(query):
    # Quoted subject matter alone should not route a translation to its topic.
    return bool(re.search(
        r"翻译(?:成|为|到)(?:中文|英文|英语|日语|法语|德语|西班牙语)|只给译文|"
        r"^(?:please )?translate\b.*\b(?:into|to) (?:english|chinese|japanese|french|german)\b",
        query,
    ))


# Remove explicit task exclusions before both lexical and semantic retrieval.
# Keep negative constraints on *how* to do a task, e.g. "without stashing".
_EXCLUDED = re.compile(
    r"(?:不要|不用|不必|不需要|无需|禁止|请勿|(?<![\u3400-\u9fff])别|请别|先别)(?!\s*(?:切换|切分支|暂存|stash|提交|安装|联网|写文件))"
    r"|\b(?:do not|don't|don’t|never|skip|no need to)\s+"
)
_CLAUSE_END = re.compile(r"[,;。.!?，！？；\n]|(?:只需|只要|而是|改为)|\b(?:instead|but|just)\b")
_REQUEST_END = re.compile(r"[,;。!?，！？；\n]|\.(?=\s|$)|(?:只需|只要|而是|改为)|\b(?:instead|but|just)\b")


def positive_request(query):
    """Drop only the remainder of a negated clause, keeping independent requests."""
    if profile() == "next":
        from .intent import positive
        from .request_focus import mask
        masked, restore = mask(query)
        # A path such as ./pkg/page.ts is inside the denied instruction.
        return restore(_exclude(positive(masked, restore), _REQUEST_END))
    return _exclude(query)


def _exclude(query, boundary=_CLAUSE_END):
    if not _EXCLUDED.search(query):
        return query
    kept = []
    start = 0
    while match := _EXCLUDED.search(query, start):
        kept.append(query[start:match.start()])
        end = boundary.search(query, match.end())
        if end is None:
            break
        start = end.end()
    else:
        kept.append(query[start:])
    return " ".join(kept).strip(" ,;。.!?，！？；")


def formatting_only(query):
    if profile() == "next":
        from .deliverables import constrained_output
        from .intent import literal
        from .request_focus import QUOTED, formatting_scope
        if literal(query):
            return True
        if constrained_output(QUOTED.sub(" … ", query)) or re.search(
            r"(?:技能|skill).{0,15}(?:预设|启用|禁用|部署|注销|安装|移除)|"
            r"(?:工作树|工作副本|work[ -]?tree).{0,55}(?:给|便于|方便|用于).{0,32}排版", query
        ):
            return False
        if re.search(r"排版(?:应用|软件|程序|工具|系统|模块|引擎|插件|建议|意见|规则|规范)|双向排版|"
                     r"重排(?:迭代|任务|优先级|冲刺|项目|工期|故事|排期)|"
                     r"(?:审计|决策|评估|分析).{0,70}按(?:收益|价值|得分|风险|权重|成本)排个序", query):
            return False
        query = formatting_scope(query)
    elif experimental():
        from .candidate import simple_text
        if simple_text(query):
            return True
    return bool(re.search(
        r"(?:只给|只输出|只需|仅需|请把|帮我把|^把|给).{0,100}(?:重排|排版|排个序|按字母|加上?双引号|转[为成][大小]写|改[为成][大小]写)"
        r"|(?:去重|重复.{0,14}(?:删掉|去掉|移除)).{0,32}(?:顺序|输出|只保留)"
        r"|(?:只用|只需|仅需|只要|只做).{0,20}(?:空格缩进|缩进格式)"
        r"|^(?:please )?(?:alphabetize|uppercase|lowercase|reformat)\b",
        query,
    ))


def query_parts(query):
    tokens = terms(query) - IGNORE
    compact = re.sub(r"\s+", "", query)
    for word, extra in HINTS.items():
        if word in compact:
            tokens.update(terms(extra) - IGNORE)
    intents = {name for name, rules in RULES.items()
               if any(all(p.search(query) or p.search(compact) for p in rule) for rule in rules)}
    if experimental():
        from .candidate import match
        intents = match(query, compact, intents)
    if profile() == "next":
        from .intent import evidence
        intents.update(evidence(query))
    if profile() == "next" and "receiving-code-review" in intents and re.search(
        r"(?:请|帮我|帮忙|^)(?:审[查阅]|评审|走查)|"
        r"(?:一份|给出|写出|提供|出具|写个)[^,;。!?\n]{0,28}(?:合并请求|补丁|代码).{0,6}(?:审查|评审)意见|"
        r"\b(?:review|audit) (?:the |this |our )?"
        r"(?:(?:attached|submitted|new|latest) )?(?:patch|code|change|pr\b|pull request|merge request|diff|commit)|"
        r"\b(?:do|perform|conduct|give|provide) (?:a |me a )?(?:\w+ ){0,2}code review\b", query
    ) and not re.search(r"收到|回复|回应|采纳|反馈|别人|审查者|评论|(?:建议|意见).{0,6}(?:合理|正确|成立)|"
                        r"\b(?:received|respond|address|reviewer|feedback|existing comments?)\b", query):
        intents.discard("receiving-code-review")
    if intents & {'swiftui-pro','rust-review','receiving-code-review','requesting-code-review'}:
        intents.discard('code-reviewer')
    # Idiomatic style and ownership constraints refine a Rust port or review.
    # Do not collapse two independent deliverables (e.g. port AND review).
    if intents & {"rust-port", "rust-review"}:
        intents.discard("rust-best-practices")
    return tokens, intents


def named_intents(skills, query):
    """Recognize literal compound skill names in prose, including new library entries."""
    result = set()
    for skill in skills:
        name = norm(skill.name)
        if name == "skill-discovery":
            continue
        if "-" not in name or len(name) < 5:
            continue
        phrase = re.escape(name).replace(r"\-", "[- ]")
        if re.search(r"(?<![a-z0-9-])" + phrase + r"(?![a-z0-9-])", query):
            result.add(name)
    return result


def score(row, query, tokens, intents):
    name = norm(row.name)
    if query in (name, row.id.casefold()):
        return 10000
    names = terms(name)
    tags = terms(" ".join(row.tags or []))
    description = norm(row.description or "")
    body = terms(description)
    points = 90 if name in intents else 0
    if len(name) >= 3 and re.search(r"(?<![a-z0-9-])"+re.escape(name)+r"(?![a-z0-9-])",query):
        points += 5
    for t in tokens:
        if t in names:
            points += 12
        elif t in tags:
            points += 8
        elif t in body or (len(t)>1 and t[0]>="\u3400" and t in description):
            points += 3
        elif len(t)>=4 and any(s.startswith(t) for s in names):
            points += 5
    return min(points, 9999)
