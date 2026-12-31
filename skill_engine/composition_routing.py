"""Public projection of the ponytail pilot. The inventory still owns all three rows."""
import re

from . import composition
from .retrieval import norm, query_parts

ENTRY = composition.NAME
MEMBERS = dict(zip(composition.MEMBERS, composition.MODES))
REFERENCES = {"repository": "references/audit.md", "changes": "references/review.md"}
NAMES = {ENTRY, *MEMBERS}

_INVOKE = re.compile(r"(?<![a-z0-9_-])(?:ponytail:)?(ponytail-(?:review|audit|quality))(?![a-z0-9_-])")
_AUDIT = re.compile(r"(?:审[查阅计]|评审|走查)(?:一下)?(?:整个|这[个份套]|全|当前|我的)?(?:项目|代码库|仓库)|"
                    r"(?:项目|代码库|仓库)(?:做|进行)(?:一次)?(?:全面)?(?:审查|审计)|"
                    r"\b(?:review|audit|inspect) (?:(?:the|my|this|our|whole|entire) )*(?:repo(?:sitory)?|codebase)\b")
_LEAN = re.compile(r"冗余|精简|简化|过度(?:设计|工程|抽象)|不必要|多余抽象|"
                   r"\b(?:redundant|over.?engineer\w*|unnecessary|simplif\w*|excess complexity)\b")
_REPO = re.compile(r"项目|代码库|仓库|全[仓库]|整[仓库]|\b(?:repo(?:sitory)?|codebase|whole project)\b")
_CHANGE = re.compile(r"改动|变更|提交|补丁|合并请求|暂存|(?:这次|刚才|最近|本次)的?修改|"
                     r"\b(?:patch|pr|pull request|merge request|diff|commits?|changes|(?:this|that|the|a) change)\b")
_PLAIN = re.compile(r"(?:请|帮我|请帮我|please )?(?:审查|检查|评审|review|check|inspect)\s*(?:一下)?\s*"
                    r"(?:(?:this|these|my|the|last|latest|uncommitted|staged|这个|这份|刚才的|上一?次|最近的?|未)\s*)*"
                    r"(?:pr|patch|diff|pull request|commits?|changes?|提交|改动|修改|变更|补丁|合并请求)[。.!?]*")
_OTHER = re.compile(r"审查请求|评审请求|审查反馈|审查意见回复|评审(?:者|人|让我|认为)|"
                    r"\b(?:request (?:a )?review|reviewer|review request|review (?:feedback|comments?))\b")
_COST_QUESTION = re.compile(r"哪些|只看|只挑|逐条|列出|指出|能否|是否")
_COST_DETAIL = re.compile(r"复杂度|写多了|(?:删|砍|去掉).{0,10}(?:封装|抽象|依赖)|"
                          r"(?:依赖|抽象|封装).{0,8}(?:删|砍|去掉)|(?:替换|换成|改用|直接用)标准库")


def mode(query):
    """Only select a reference if intent is unambiguous. The entry can ask for scope."""
    explicit = {MEMBERS[name] for name in _INVOKE.findall(query) if name in MEMBERS}
    if explicit:
        return next(iter(explicit)) if len(explicit) == 1 else None
    if _PLAIN.fullmatch(query):
        return "changes"
    cost_review = _COST_QUESTION.search(query) and _COST_DETAIL.search(query)
    if _OTHER.search(query) or not (_AUDIT.search(query) or _LEAN.search(query) or cost_review):
        return None
    repo, change = bool(_REPO.search(query)), bool(_CHANGE.search(query))
    if repo != change:
        return "repository" if repo else "changes"
    return None


class Projection:
    """Pin the public identity before retrieval, including non-manager registrations."""
    def __init__(self, manager, skills, record):
        self.record = record
        self.uid = record["id"]
        self.members = record["members"]
        expected = {ENTRY: self.uid, **self.members}
        self.reserved = NAMES if record["active"] or record.get("invalid") else {ENTRY}
        invalid = bool(record.get("invalid"))
        if record["active"]:
            # A same-name reinstall, ID reuse, or duplicate must not inherit this approval.
            actual = [(s.name, s.id) for s in skills
                      if norm(s.name) in NAMES or s.id in expected.values()]
            invalid |= sorted(actual) != sorted(expected.items())
            invalid |= manager.paths.get(self.uid) != manager.library / ENTRY
        self.active = record["active"] and not invalid
        hidden = set(MEMBERS) if self.active else self.reserved
        self.hidden_ids = {expected[n] for n in hidden if expected[n]}
        self.hidden_ids.update(s.id for s in skills if norm(s.name) in hidden)
        self.blocked = {norm(uid) for uid in self.hidden_ids}
        if not self.active:
            self.blocked.update(hidden)

    def canonical(self, q):
        if self.active:
            match = _INVOKE.fullmatch(q.removeprefix("/"))
            if match:
                return ENTRY
        return q

    def ranked_audit(self, q):
        # Asking to conduct an audit and order its findings differs from reformatting a report.
        return (self.active and mode(q) == "repository" and _LEAN.search(q)
                and not re.search(r"[“`「\"]|按字母|排版", q)
                and re.search(r"(?:做|开展|进行).{0,18}(?:审计|审查)(?!报告|清单|结果).{0,90}"
                              r"按(?:收益|价值|风险|成本)排(?:个)?序", q))

    def intents(self, q, found):
        if not self.active:
            return found
        if _INVOKE.search(q):
            return (found - MEMBERS.keys() - {"code-reviewer", "ponytail"}) | {ENTRY}
        if MEMBERS.keys() & found:
            return (found - MEMBERS.keys()) | {ENTRY}
        # Preserve specialist reviews and requests with an explicit concern.
        if found and not (found == {"code-reviewer"} and "code-reviewer" not in q
                          and (_PLAIN.fullmatch(q) or _LEAN.search(q))):
            return found
        return {ENTRY} if mode(q) else found

    def info(self, uid, q, file="SKILL.md"):
        if not self.active or uid != self.uid:
            return {}
        scope = mode(q)
        if not scope:
            # Existing scoped rules may recognize a task without a review verb.
            requested = MEMBERS.keys() & query_parts(q)[1]
            if len(requested) == 1:
                scope = MEMBERS[requested.pop()]
        if file != "SKILL.md":
            if scope and file != REFERENCES[scope]:
                raise PermissionError("reference does not match composition mode")
            scope = next((k for k, v in REFERENCES.items() if v == file), None)
        return {"composition": dict(mode=scope, file=REFERENCES[scope])} if scope else {}


def project(manager, home, skills):
    manager._pilot_ids = {s.id for s in skills if norm(s.name) in NAMES}
    try:
        record = composition.visibility(home)
    except (OSError, ValueError, RuntimeError):
        # Quarantine the pilot without making every other skill or the console inaccessible.
        record = dict(id="", active=False, members=dict.fromkeys(MEMBERS, ""), invalid=True)
    if record is None:
        return tuple(skills)
    view = manager.composition = Projection(manager, skills, record)
    return tuple(s for s in skills if s.id not in view.hidden_ids)


def verify(manager, uid):
    """A retained Router must not reuse a member's old ID after publication."""
    if uid not in manager._pilot_ids:
        return
    view = manager.composition
    if ((view and uid in view.hidden_ids)
            or composition.visibility(manager._home) != (view.record if view else None)):
        raise PermissionError("composition changed or guide is private")
