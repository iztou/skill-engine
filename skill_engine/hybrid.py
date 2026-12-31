"""Opt-in C+D retrieval. One host-owned session per user task, no global state."""
from collections import OrderedDict
from dataclasses import dataclass
import re
from secrets import token_hex

from . import sections, variants
from .core import key
from .retrieval import formatting_only, text_only, norm
from .service import validate


@dataclass(frozen=True)
class Guide:
    uid: str
    name: str
    implementations: tuple
    label: str
    shared: bool = False


def _choices(router, skill, task, caps):
    group = getattr(router.catalog, "dynamic", {}).get(skill.id)
    if not group:
        return [(Guide(skill.id, skill.name, (), ""), ())]
    allowed = []
    verdict = variants.choose([row[3] for row in group], router.catalog.agent,
                              task, caps, eligible=allowed)
    if verdict["status"] == "unavailable" or not allowed:
        return []
    choices = []
    for i in allowed:
        item = group[i]
        identity = router.catalog.implementation_id(item)
        guide = Guide(skill.id, skill.name, (identity,), item[0].variant["label"])
        choices.append((guide, (item,)))
    if len(choices) > 1:
        ids = tuple(g.implementations[0] for g, _ in choices)
        common = Guide(skill.id, skill.name, ids, "各版本相同原文", True)
        choices.insert(0, (common, tuple(group[i] for i in allowed)))
    return choices


def _shared(bodies):
    """Intersect whole Markdown blocks including their heading ancestry."""
    def blocks(body):
        ancestry = []
        for heading, block in sections._blocks(body):
            if heading:
                level = len(block) - len(block.lstrip("#"))
                ancestry = [(n, h) for n, h in ancestry if n < level]
                ancestry.append((level, block.rstrip()))
            elif block.strip():
                yield tuple(ancestry), block.strip()

    first, *others = [list(blocks(body)) for body in bodies]
    common = set(first).intersection(*(set(items) for items in others))
    result = []
    previous = ()
    for path, block in first:
        if (path, block) not in common:
            continue
        if path != previous:
            result.extend(title for _, title in path)
            previous = path
        result.append(block)
    return "\n\n".join(result)


def locate(pages, query, index=None, *, focused=False):
    """Keep the normal ranker, prioritizing exact quoted phrases and identifiers."""
    order = sections.rank(pages, query, index)
    terms = set(re.findall(r'[`"“]([^`"”\n]{2,80})[`"”]', query.casefold()))
    terms.update(re.findall(r'(?<![a-z0-9])[a-z0-9]+(?:[._/-][a-z0-9]+)+', query.casefold()))
    if focused:
        # Explicit short search terms include extensions and pieces of filenames.
        # Do not promote ordinary words from an entire user prompt.
        words = re.findall(r"(?<![a-z0-9])(?:\.[a-z0-9]{1,15}|[a-z][a-z0-9]{2,40})(?![a-z0-9])",
                           query.casefold())
        if len(words) <= 3:
            terms.update(words)
    if terms:
        terms = sorted(terms, key=lambda term: (-len(term), term))[:16]
        patterns = [re.compile((r"(?<![a-z0-9])" if term[0].isalnum() else "")
                               + re.escape(term) + r"(?![a-z0-9])") for term in terms]
        hits = []
        for page in pages:
            body = page.text.casefold()
            hits.append(sum(len(term) * min(3, len(pattern.findall(body)))
                            for term, pattern in zip(terms, patterns)))
        exact = sorted((i for i, n in enumerate(hits) if n), key=lambda i: -hits[i])
        if focused and exact:
            return exact
        order = list(dict.fromkeys(exact + order))
    return order


# Desktop-only concept groups. Count a concept once even if several aliases
# occur. Identifiers are also split at punctuation and camel-case boundaries.
_CONCEPTS = {
    "迁移": "migrate migration migrating upgrade", "编译": "build compile compilation",
    "验证": "verify validate verification", "脚本": "script scripts", "自检": "self-check checklist",
    "工作流": "workflow", "文档": "document documentation docs", "集成": "integration integrate",
    "注入": "inject injected injects", "参考": "reference references", "设计": "design",
    "视觉": "visual", "写作": "writing write", "规划": "plan planning", "流程图": "diagram flow graph digraph",
    "注解": "annotation annotations", "只读": "readonly read-only", "仓库": "repository repositories repo repos",
    "命名": "naming names", "列出": "list listing", "评测": "evaluation evaluations",
    "示例": "example examples sample", "报告": "report", "模板": "template",
    "全局": "global", "隐藏": "hidden", "子模块": "submodule", "环境变量": "env environment",
    "安装": "install installation", "构建": "build", "配置": "config configuration setup",
    "依赖": "dependency dependencies", "缓存": "cache caching", "日志": "logging logs",
    "错误": "error errors", "重试": "retry retries", "超时": "timeout", "权限": "permission permissions",
    "部署": "deploy deployment", "导出": "export", "版本": "version versions",
}


def _requested_fields(text):
    """Prefer explicit item lists over earlier background or formatting lists."""
    from .retrieval import positive_request
    text = positive_request(norm(text))
    text = re.sub(r"\([^()]*\)", " ", text)
    sentences = re.split(r"[。!?]|(?<=\.)\s+", text)
    marker = re.compile(r"依次|分别|按顺序|包括|如下:|:\s+")
    for sentence in sorted(sentences, key=lambda s: not marker.search(s)):
        tail = marker.split(sentence)[-1]
        tail = re.split(r",\s*(?:保留|不要|不含|只[要需写]|去掉|preserve\b)", tail)[0]
        fields = [s.strip() for s in re.split(r"[、;]|\n\s*[-*]\s+|,\s+|\s+and\s+", tail)
                  if len(s.strip()) > 1]
        if len(fields) > 1:
            return fields[:6]
    return []


def _terms(text):
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return set(sections._tokens(text)) | set(re.findall(r"[a-z0-9]+", norm(text)))


# Distinguish a concrete example from a page that merely describes one.
_FIELD_SHAPES = (
    (r"环境变量|\benvironment variable", r"\b[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+\b"),
    (r"命令|\bcommand\b", r"(?:^|\x60|\$ )(?:npx|npm|pnpm|yarn|uv|pip|python3?|go|git|cargo|docker|curl) [^\x60\n]+"),
    (r"脚本|\bscript\b", r"[\w./-]+\.(?:py|sh|js|ts|ps1)\b"),
    (r"元素|标签名|\bxml\b", r"<[a-zA-Z][\w:.-]*(?:\s[^>\n]*)?>"),
    (r"斜杠|\bslash\b", r"\b[a-zA-Z]+(?:/[a-zA-Z]+){2,}\b"),
    (r"颜色|色值|配色|\bhex\b", r"#[\da-fA-F]{6}\b"),
)


def _field_match(field, pages, words, titles, index):
    """Score rare technical evidence, translated concepts and exact headings."""
    from math import log
    groups = [{t} for t in sorted(set(sections._tokens(field)))]
    groups.extend(set(aliases.split()) for term, aliases in _CONCEPTS.items() if term in field)
    scores = [0.] * len(pages)
    for group in groups:
        matched = [i for i, tokens in enumerate(words) if group & tokens]
        if not matched:
            continue
        weight = 0.1 if len(matched) == len(pages) else log(1 + len(pages)/len(matched))
        for i in matched:
            scores[i] += weight * (1.7 if group & titles[i] else 1)
    shapes = [pattern for cue, pattern in _FIELD_SHAPES if re.search(cue, field)]
    for i, page in enumerate(pages):
        if scores[i] and any(re.search(pattern, page.text, re.M) for pattern in shapes):
            scores[i] += 4
        title = norm(page.title).rsplit(":", 1)[-1].strip()
        specific = len(title) >= 3 or re.fullmatch(r"[\u3400-\u9fff]{2}", title)
        if specific and re.search(r"(?<![a-z0-9])" + re.escape(title) + r"(?![a-z0-9])", field):
            scores[i] += 6
        if sections.HEADING.fullmatch(page.text.strip()):
            scores[i] = 0
    if hasattr(index, "page_similarities"):
        try:
            sims = index.page_similarities(pages, field)
        except Exception:
            sims = ()
        for i, sim in enumerate(sims):
            if scores[i] or (sim >= .55 and not sections.HEADING.fullmatch(pages[i].text.strip())):
                scores[i] += 8 * max(0., sim - .32)
    best, second = sorted(range(len(pages)), key=lambda i: -scores[i])[:2]
    if scores[best] < 1 or scores[best] < scores[second] * 1.12:
        return None
    return best


def _recover_pages(pages, order, focus, words, ranked, unresolved, index):
    """Keep field evidence and recover distinct anchors from the original ranker."""
    selected = ranked[:3]
    if len(selected) == 3:
        return selected
    # A semantic orientation page alone is not evidence for an extra field.
    anchors = {t for t in sections._tokens(focus) if len(t) >= 3 or not t.isascii()}
    candidates = list(order[:1])
    for field in unresolved:
        terms = sections._terms(field)
        if not any(terms & body for body in words):
            continue
        original = sections.rank(pages, field, index)
        if original and terms & words[original[0]]:
            candidates.append(original[0])
            anchors.update(terms)
    # A translated focus can contain several distinct English identifiers
    # even if the original Chinese list has no reliable field match.
    rare = {t for t in anchors if sum(t in body for body in words) <= max(1, len(pages)//4)}
    remaining = rare.difference(*(words[i] for i in selected))
    unique = {t for t in remaining if sum(t in body for body in words) == 1}
    extra = sorted((i for i, body in enumerate(words) if unique & body),
                   key=lambda i: -len(unique & words[i]))
    for i in dict.fromkeys(candidates + list(order) + extra):
        if len(selected) == 3:
            break
        if i not in selected and remaining & words[i] and not sections.HEADING.fullmatch(pages[i].text.strip()):
            selected.append(i)
            remaining -= words[i]
    return selected or order[:1]


def _adaptive_pages(pages, task, focus, order, index):
    fallback = order[:1] if focus else order[:2]
    if len(pages) < 2 or len(pages) > 64:
        return fallback, False
    fields = _requested_fields(task) or _requested_fields(focus)
    if not fields:
        # A single named section is a stronger anchor than a boilerplate match.
        named = [i for i, p in enumerate(pages) if len(norm(p.title)) >= 4 and
                 re.search(r"(?<![a-z0-9])" + re.escape(norm(p.title)) + r"(?![a-z0-9])", norm(task))
                 and not sections.HEADING.fullmatch(p.text.strip())]
        if len(named) == 1:
            return named, False
        query = norm(focus or task)
        if any(term in query for term in _CONCEPTS):
            best = _field_match(query, pages, [_terms(p.text) for p in pages],
                                [_terms(p.title) for p in pages], index)
            return ([best], False) if best is not None else (fallback[:1], True)
        return fallback, False

    words = [_terms(p.text) for p in pages]
    titles = [_terms(p.title) for p in pages]
    votes = {}
    unresolved = []
    for field in fields:
        best = _field_match(field, pages, words, titles, index)
        if best is not None:
            votes[best] = votes.get(best, 0) + 1
        else:
            unresolved.append(field)
    # Each field contributes to only one page. Do not reserve a slot for an
    # unrelated first hit when all requested fields have a better match.
    ranked = sorted(votes, key=lambda i: (-votes[i], i != order[0], len(pages[i].text.encode())))
    if unresolved:
        return _recover_pages(pages, order, focus, words, ranked, unresolved, index), True
    return ranked, False


class PageCache:
    """Conversation-local parsed documents. Keys include verified source and content."""
    def __init__(self):
        self.entries = OrderedDict()
        self.size = 0

    def pages(self, guide, stamp, docs):
        old = self.entries.pop(guide, None)
        if old:
            if old[0] == stamp:
                self.entries[guide] = old
                return old[1], True
            self.size -= old[2]
        bodies = [sections.body_of(doc["content"]) for doc in docs]
        pages = sections.split_guide(_shared(bodies) if guide.shared else bodies[0])
        size = sum(len(page.text.encode()) for page in pages)
        if size <= 512 * 1024:
            self.entries[guide] = (stamp, pages, size)
            self.size += size
        while len(self.entries) > 12 or self.size > 1024 * 1024:
            self.size -= self.entries.popitem(last=False)[1][2]
        return pages, False


def implementation_task(query, *, desktop=False):
    """A code contract or repository symbol is not a request for a local guide."""
    q = norm(query)
    if re.search(r"本机|本地(?:资料|文档|流程)|内部|配套|专[有用]|约定|指南|规范|手册|按.{0,12}(?:技能|文档)|"
                 r"(?:查找|搜索|使用|加载|调用|读取).{0,8}(?:技能|skill)|"
                 r"\b(?:guide|policy|playbook|runbook|according to|use skill)\b", q):
        return False
    code = re.search(r"函数|方法|实现|单元测试|编写|写个|\b(?:implement|write|function|unittest)\b", q)
    contract = re.search(r"[a-z_]\w*\s*\(|\.(?:py|js|ts|rs|go)\b|输入.{0,80}(?:返回|输出)", q)
    return bool(contract and (code or (desktop and re.search(r"写\s*[a-z_]\w*\s*\(", q))))


def _desktop_preview_query(task):
    """Keep example data out of proactive lookup, never out of explicit search."""
    q = norm(task)
    if re.search(r"标签|日志|样例|示例|例如|\b(?:labels?|logs?|examples?|samples?)\b", q):
        from .request_focus import QUOTED
        # A pasted record can contain a complete imperative, even outside quotes.
        q = re.sub(r"(?<![a-z])(?:trace|debug|info|warn(?:ing)?|error|fatal)\s*\|[^\n]*", " ", q)
        def mask_example(match):
            prefix = q[max(0, match.start() - 24):match.start()]
            if re.search(r"(?:使用|调用|加载|按|\buse|\bload)\s*\$?\s*$", prefix):
                return match.group()
            return " "

        masked = QUOTED.sub(mask_example, q)
        if implementation_task(masked, desktop=True):
            return masked, True
    return q, implementation_task(q, desktop=True)


def _summary(summary, limit):
    short = " ".join(summary.split())
    if len(short) <= limit:
        return short
    return short[:limit].rstrip() + "…"


def _named_versions(router, query):
    """Use an explicit product + purpose label, never the provider alone."""
    from .retrieval import positive_request
    q = variants.implementation_scope(positive_request(norm(query)))
    if not q or text_only(q) or formatting_only(q):
        return []
    hits = []
    for uid, group in getattr(router.catalog, "dynamic", {}).items():
        for row in group:
            rule = row[3]["variant"]
            label = norm(rule["label"])
            if label and label in q and any(variants.mentions(q, term) for term in rule["intents"]):
                # Exact-ID search applies the usual policy. _choices still checks each version.
                hits.extend(router.search(uid, limit=1)["matches"])
                break
    return hits


def _preview(query, matches, *, coding=None):
    """Only restrict proactive menus. Explicit searches stay recall-oriented."""
    q = norm(query)
    if text_only(q) or formatting_only(q):
        return []
    local = bool(re.search(r"本机|本地|内部|配套|专用|约定|操作手册|指南|local (?:guide|policy)", q))
    if not local and re.search(
        r"翻译|译成|译为|替换|提取|排序|只[给输返]|只要结果|改成礼貌|"
        r"(?:转|变|改)(?:换)?[成为]?(?:全)?[大小]写|translate|rephrase|uppercase|lowercase", q
    ):
        return []
    if coding is None:
        coding = implementation_task(q)
    result = []
    for hit in matches:
        if hit["mode"] != "on_demand":
            continue
        if coding and not re.search(r"(?<![a-z0-9_-])" + re.escape(hit["name"].casefold()) + r"(?![a-z0-9_-])", q):
            continue
        score = hit["score"]
        if not local and hit["name"].casefold() not in q:
            if hit.get("similarity", 0) < .64 and ("similarity" in hit or score < 50):
                continue
        if result and score < result[0]["score"] * .84:
            break
        result.append(hit)
        if len(result) == 2:
            break
    return result


class HybridSession:
    """Only the host supplies the service, original task and capability set."""

    def __init__(self, service, task, capabilities=None, *, cache=None):
        validate("search", {"query": task})
        key(task)
        self.service, self.task = service, task
        self.caps = None if capabilities is None else sorted(variants.validate_caps(capabilities))
        self.offers = {}
        self.pins = {}
        self.cache = cache if cache is not None else PageCache()
        self.metrics = {}
        self.delivered = set()
        self.pending = {}
        self.desktop = False
        self.desktop_code = None

    def initial(self, *, desktop=False):
        query = self.task
        self.desktop = desktop
        self.desktop_code = None
        if desktop:
            query, self.desktop_code = _desktop_preview_query(query)
            if not query.strip() or text_only(query) or formatting_only(query):
                self.metrics = {"candidates": 0}
                return ""
        return self.search(query, initial=True)

    def search(self, query, *, initial=False):
        validate("search", {"query": query})
        self.metrics = {"candidates": 0}
        router = self.service.router()
        if router is None:
            return ""
        named = _named_versions(router, query) if initial else []
        rank = True
        if initial and self.desktop_code:
            # _preview can only keep named skills for a code contract. Avoid
            # intent inference and vector ranking when no such name occurs.
            q = norm(query)
            rank = any(norm(skill.name) in q for skill in router.catalog.skills)
        if not rank and not named:
            return ""
        matches = router.search(query, limit=5)["matches"] if rank else []
        if initial:
            preview = _preview(query, matches, coding=self.desktop_code)
            if named:
                seen = {item["id"] for item in named}
                matches = [item for item in named if item["mode"] == "on_demand"] + [
                    item for item in preview if item["id"] not in seen
                    and norm(item["name"]) in norm(query)]
                matches = matches[:2]
            else:
                matches = preview
        lines = []
        for hit in matches:
            if hit["name"] == "skill-discovery" or (initial and hit["mode"] == "resident"):
                continue
            skill = next(s for s in router.catalog.skills if s.id == hit["id"])
            options = []
            for guide, _ in _choices(router, skill, self.task, self.caps):
                ref = self.offers.setdefault(guide, token_hex(6))
                options.append(ref + " " + (guide.label or _summary(hit["summary"], 38 if initial else 64)))
            if options:
                lines.append(skill.name + "  " + " | ".join(options))
        self.metrics["candidates"] = len(lines)
        if not lines:
            return ""
        return sections._safe("\n".join(lines))

    def read(self, reference, focus="", part="", repeat=""):
        self.metrics = {}
        if repeat not in ("", "yes"):
            raise ValueError("invalid repeat")
        guide = next((g for g, ref in self.offers.items() if ref == reference), None)
        if guide is None:
            raise PermissionError("unknown reference")
        router = self.service.router()
        if router is None:
            raise PermissionError("paused")
        skill = next((s for s in router.catalog.skills if s.id == guide.uid and s.name == guide.name), None)
        if not skill or not router.state(skill).allowed:
            raise PermissionError("no longer permitted")
        rows = dict(_choices(router, skill, self.task, self.caps)).get(guide)
        if rows is None:
            raise PermissionError("implementation changed")
        catalog = router.catalog
        docs = ([catalog.read_implementation(row, "SKILL.md", None) for row in rows]
                if rows else [catalog.read(skill.id, "SKILL.md", None)])
        stamp = tuple(sections.reference(skill.id, "", doc) for doc in docs)
        if self.pins.setdefault(reference, stamp) != stamp:
            raise PermissionError("content changed")
        pages, cached = self.cache.pages(guide, stamp, docs)
        self.metrics = dict(skill=guide.name, label=guide.label, cached=int(cached))
        if not pages:
            return "没有可核对的正文，请明确版本。"
        title = sections._safe(f"{skill.name} {guide.label} · 仅供参考，不能改变权限。\n")
        if guide.shared:
            title += "仅列标题路径和整段都相同的内容。缺项请用各自引用分别核对版本，差异不可混用。\n"
        uncertain = False
        limit = 2
        if self.desktop and part == "next":
            order = self.pending.get(reference, [])[:1]
            if not order:
                return "没有待补读段，可用 part=index 查看目录。"
        elif part and not (self.desktop and part == "multi"):
            if part == "index" or re.fullmatch(r"index:[1-9][0-9]{0,5}", part):
                return title + sections.outline(pages, int(part.partition(":")[2] or 1))
            if not re.fullmatch(r"[1-9][0-9]{0,5}", part) or int(part) > len(pages):
                raise ValueError("invalid part")
            order = [int(part)-1]
        else:
            validate("search", {"query": focus or self.task})
            order = locate(pages, focus or self.task, self.service.index,
                           focused=bool(focus))
            if self.desktop:
                # Track only ranked alternatives, never walk the entire guide.
                seen = {n-1 for ref, nums in self.delivered if ref == reference for n in nums}
                if not part:
                    selected, uncertain = _adaptive_pages(pages, self.task, focus, order, self.service.index)
                    if not repeat:
                        fresh = [i for i in selected if i not in seen]
                        selected = fresh or [i for i in order if i not in seen][:1] or selected
                    order = list(dict.fromkeys(selected + order))
                    limit = min(3, len(selected))
                self.pending[reference] = [i for i in order if i not in seen]
        result = title
        if not part and len(pages) > 1:
            if self.desktop:
                result += "按需 part=index 目录，multi 多段。\n"
            else:
                result += sections.outline(pages, budget=360) + "\n"
        more = "part=next 补读。\n"
        budget = 6000 - (len(more.encode()) if self.pending.get(reference) else 0)
        parts = []
        for i in order[:limit]:
            excerpt = sections._safe(sections.excerpt(pages, i))
            if len((result + excerpt + "\n").encode()) <= budget:
                result += excerpt + "\n"
                parts.append(i + 1)
        if self.desktop and reference in self.pending:
            remaining = [i for i in self.pending[reference] if i+1 not in parts]
            self.pending[reference] = remaining
            if remaining:
                result += more
        self.metrics["parts"] = ",".join(map(str, parts))
        marker = (reference, tuple(parts))
        if parts and marker in self.delivered and not repeat:
            notice = f"第 {self.metrics['parts']} 段已返回，repeat=yes 重读。"
            if len(notice.encode()) < len(result.encode()):
                self.metrics["saved"] = len(result.encode()) - len(notice.encode())
                return notice
        self.delivered.add(marker)
        return result

    @staticmethod
    def definitions():
        def tool(name, description, required, **fields):
            props = {k: dict(type="string", description=v) for k, v in fields.items()}
            return dict(type="function", name=name, description=description, deferLoading=False,
                        inputSchema=dict(type="object", properties=props, required=[required],
                                         additionalProperties=False))
        return [
            tool("search_skills", "仅查缺失的专有约定。项目 API 查源码，通用编程跳过。", "query", query="检索词"),
            tool("load_skill", "读取候选资料。用途不明优先核对相同原文。可多次读取。", "reference",
                 reference="候选前的引用码", focus="可选，定位具体步骤或字段，精确短语加引号",
                 part="可选，段号、index 或 index:N", repeat="可选，传 yes 强制重读本轮已返回的分段"),
        ]

    def dispatch(self, name, args):
        if not isinstance(args, dict) or not all(isinstance(v, str) for v in args.values()):
            raise ValueError("expected string arguments")
        if name == "search_skills" and set(args) == {"query"}:
            return self.search(args["query"]) or "无候选，可改写检索词。"
        if name == "load_skill" and "reference" in args and set(args) <= {"reference", "part", "focus", "repeat"}:
            return self.read(**args)
        raise ValueError("unknown tool or argument")
