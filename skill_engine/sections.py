"""Lossless Markdown partitioning and bounded, version-pinned excerpts."""
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import math
import re
import shlex
import secrets

from .hooks import Context, END, MARK
from .local_ipc import INITIAL_BYTES
from .retrieval import norm, positive_request

PAGE_BYTES = 3000
INDEX_BYTES = 1000
HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+)")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


@dataclass(frozen=True)
class Page:
    text: str
    title: str
    start: int


def _blocks(body):
    """Yield headings, paragraphs and intact fenced examples in original order."""
    lines = iter(body.splitlines(keepends=True))
    paragraph = []
    for line in lines:
        fence = FENCE.match(line)
        heading = HEADING.match(line)
        if (fence or heading or not line.strip()) and paragraph:
            yield "", "".join(paragraph)
            paragraph = []
        if fence:
            marker = fence[1]
            code = [line]
            for inner in lines:
                code.append(inner)
                tail = inner.lstrip(" ")
                if (len(inner) - len(tail) <= 3 and tail.startswith(marker)
                        and not tail.lstrip(marker[0]).strip()):
                    break
            yield "", "".join(code)
        elif heading:
            yield " ".join(heading[1].split())[:90], line
        elif line.strip():
            paragraph.append(line)
        else:
            yield "", line
    if paragraph:
        yield "", "".join(paragraph)


def _pieces(block):
    """Prefer whole lines. Even a single giant line must remain recoverable."""
    if len(block.encode()) <= PAGE_BYTES:
        yield block
        return
    for line in block.splitlines(keepends=True):
        data = line.encode()
        offset = 0
        while len(data) - offset > PAGE_BYTES:
            piece = data[offset:offset+PAGE_BYTES].decode("utf-8", errors="ignore")
            yield piece
            offset += len(piece.encode())
        if offset < len(data):
            yield data[offset:].decode()


def split_guide(body):
    pages, current = [], []
    size, start, title = 0, 1, "Introduction"

    def emit():
        nonlocal size, start
        if current:
            text = "".join(current)
            pages.append(Page(text, title, start))
            start += text.count("\n")
            current.clear()
            size = 0

    for heading, block in _blocks(body):
        if heading:
            if size and "".join(current).strip():
                emit()
            title = heading
        for piece in _pieces(block):
            width = len(piece.encode())
            if size + width > PAGE_BYTES:
                emit()
            current.append(piece)
            size += width
    emit()
    return pages


def body_of(doc):
    return re.sub(r"\A---\r?\n.*?\r?\n---(?:\r?\n|$)", "", doc, count=1, flags=re.S)


def locator(uid, implementation):
    return hashlib.sha256((uid + "\0" + implementation).encode()).hexdigest()[:16]


def reference(uid, implementation, document):
    """Content address only. The reader independently checks current policy and source."""
    bound = "v1\0" + document["source"] + "\0" + document["content"]
    return locator(uid, implementation) + hashlib.sha256(bound.encode()).hexdigest()[:24]


def _safe(text):
    return text.replace(MARK, "&lt;skill-engine-context ").replace(END, "&lt;/skill-engine-context>")


def _tokens(text):
    for word in re.findall(r"[a-z0-9_][a-z0-9_.-]*|[\u3400-\u9fff]+", norm(text)):
        if word[0] >= "\u3400":
            for i in range(len(word)-1):
                yield word[i:i+2]
        else:
            word = word.strip(".-")
            if len(word) > 1 and word not in {"the", "in", "of", "do", "to", "is", "and", "for", "it", "what", "how"}:
                yield word


# Small bilingual anchors for exact technical concepts that the local model may conflate.
CONCEPTS = {
    "清单 核对 检查 排除": "checklist",
    "格式 归档 压缩包 导出包 文件结构": "format",
    "描述 触发": "description triggering",
    "优化": "optimization optimize",
    "修改已有 修改现有 自定义": "customizing existing editing",
    "字段": "fields schema",
    "打包 交付 包装": "packaging package handoff",
    "最终": "final",
    "验收": "acceptance",
    "校验 验证": "validation validate verification",
    "定时 调度 周期 日程 排期 每周 每天 一次性": "schedules schedule",
    "群聊 群组": "channel channels group",
    "头像": "avatar avatars png",
    "一次性 单次": "once",
    "工作区": "workspace",
    "隐私 密钥 敏感": "secrets privacy",
    "安装 部署": "installation install",
    "目录 结构": "directory structure",
    "修复 修补": "repair repairs",
    "视线 注视 眼神": "gaze",
    "盲审 盲评": "blind review",
    "预算 耗时": "budget",
    "依赖 环境": "dependencies runtime",
    "测试 回归 用例": "testing test tests cases",
    "评估": "evaluation",
    "工具 边界": "tools",
}


def _terms(query):
    terms = set(_tokens(query))
    for words, tokens in CONCEPTS.items():
        if any(w in query for w in words.split()):
            terms.update(tokens.split())
    return terms


def rank(pages, prompt, semantic=None):
    if not pages:
        return []
    query = positive_request(norm(prompt))
    # Response constraints following a complete question can otherwise
    # promote irrelevant sections (for example, "do not use tools").
    question, sep, tail = query.rpartition("?")
    if sep and re.match(r"\s*(?:请)?(?:只用|用.{0,8}话回答|简答|只给|不调用|仅回答|answer briefly\b|do not use tools\b)", tail):
        query = question + sep
    terms = _terms(query)
    # Background often names the product. Prefer the actual question when
    # it has a match, without discarding requests spanning several clauses.
    clauses = [s for s in re.split(r"[。,!\n]|(?<=\.)\s+", query.partition("?")[0]) if s.strip()]
    focus = _terms(clauses[-1]) if clauses else set()
    titles = [terms.intersection(_tokens(p.title)) for p in pages]
    bodies = [Counter(t for t in _tokens(p.text) if t in terms) for p in pages]
    freq = Counter(t for counts in bodies for t in counts)
    weights = {w: math.log(1 + len(pages)/(1 + freq[w])) for w in terms}
    if focus.intersection(freq):
        # A clause immediately before a question may identify the stage
        # (e.g. final checks) while the first one just introduces the task.
        stage = _terms(clauses[-2]) if len(clauses) > 2 else set()
        for w in terms - focus:
            weights[w] *= .85 if w in stage else .4
    scores = []
    for page, title, counts in zip(pages, titles, bodies):
        score = sum(weights[t] * 2.8 for t in sorted(title))
        score += sum(weights[t] * (1 + math.log(min(n, 5)) * .4) for t, n in counts.items())
        if HEADING.fullmatch(page.text.strip()):
            score = 0
        scores.append(score)
    sims = ()
    if hasattr(semantic, "page_similarities") and len(pages) <= 64:
        try:
            sims = semantic.page_similarities(pages, query)
        except Exception:
            # A failed optional rerank must not lose an already selected skill.
            sims = ()
        for i, sim in enumerate(sims):
            if not HEADING.fullmatch(pages[i].text.strip()):
                scores[i] += 8 * max(0., sim - .22)
    # Prefer a focused excerpt. A weak second match should not consume the remaining budget.
    order = sorted(range(len(pages)), key=lambda i: -scores[i])
    first = order[0]
    best = scores[first]
    if best < 0.01 or (sims and not titles[first] and best < 2.4 and sims[first] < .50):
        # A general request deserves orientation, not an incidental name
        # match deep in a checklist. Keep all other pages discoverable.
        return [next((i for i, p in enumerate(pages) if len(p.text.strip()) > 100), first)]
    return [first] + [i for i in order[1:] if scores[i] >= .61 * best and scores[i] >= 1.0]


def outline(pages, first=1, budget=INDEX_BYTES):
    if first < 1 or first > len(pages):
        raise ValueError("invalid index position")
    parts, i, size = [], first - 1, 0
    while i < len(pages):
        end = i + 1
        while end < len(pages) and pages[end].title == pages[i].title:
            end += 1
        span = str(i+1) if i+1 == end else f"{i+1}-{end}"
        entry = f"{span} {_safe(pages[i].title)}"
        if size + len(entry.encode()) + 32 > budget:
            parts.append(f"… index:{i+1}")
            break
        parts.append(entry)
        size += len(entry.encode()) + 3
        i = end
    return " | ".join(parts)


def excerpt(pages, index):
    page = pages[index]
    if page.text.lstrip().startswith("#"):
        title = ""
    else:
        title = " " + page.title
    return f"[{index+1}/{len(pages)}{title}]\n{page.text}"


def initial(service, result, prompt, executable, *, usage=None, budget=INITIAL_BYTES,
            scoped=False, capabilities=None):
    """Leave short guides untouched. For longer ones send only entire selected pages."""
    name, doc = result["selected"], result["document"]
    body = body_of(doc["content"])
    renderer = Context(service, budget=budget)
    short = renderer.render({}, name, body)
    if not short.get("truncated"):
        if usage is not None and short["context"]:
            size = len(short["context"].encode())
            usage.update(injected_bytes=size, baseline_bytes=size, legacy_bytes=size,
                         part_count=0, initial_parts=[], trace="")
        return short["context"]
    pages = split_guide(body)
    token = reference(result["id"], result.get("origin", {}).get("implementation", ""), doc)
    if scoped:
        token = scoped_token(service, token, capabilities, secrets.token_hex(12))
        hint = section_hint(service, token, capabilities)
        prefix = (f"Partial guide · {len(pages)} parts. Read only needed parts if allowed. "
                  "Replace N with a number or index.\n" + hint)
        room = budget - sum(len(t.encode()) for t in Context.frame(name, prefix)) - 20
        if room >= 128:
            prefix += "\nContents: " + outline(pages, budget=min(room, INDEX_BYTES))
    else:
        if usage is not None:
            # Each invocation is a distinct parent, even in concurrent chats using identical files.
            token += secrets.token_hex(12)
        command = f"{shlex.quote(str(executable))} section {token}"
        prefix = (f"Partial guide · {len(pages)} parts. For follow-ups too, verify missing details "
                  "and prerequisites by reading the relevant part if allowed. Read-only command "
                  "(replace N with one number or index). Do not load all parts.\n"
                  f"{command} N\nContents: {outline(pages)}")
    chosen, output = [], ""
    for i in rank(pages, prompt, getattr(service, "index", None)):
        if not pages[i].text.strip():
            continue
        proposal = sorted([*chosen, i])
        text = prefix + "\n\n" + "\n\n".join(excerpt(pages, j).rstrip() for j in proposal)
        rendered = renderer.render({}, name, text)
        if not rendered.get("truncated") and rendered["context"]:
            chosen, output = proposal, rendered["context"]
            if len(chosen) >= 2 or len(output.encode()) >= 4200:
                break
    if not output:
        contents = renderer.render({}, name, prefix)
        if not contents.get("truncated"):
            output = contents["context"]
    if usage is not None and output:
        baseline = sum(len(text.encode()) for text in Context.frame(name, body))
        old = Context(service, budget=12000).render({}, name, body)["context"]
        usage.update(injected_bytes=len(output.encode()), baseline_bytes=baseline,
                     legacy_bytes=len(old.encode()), part_count=len(pages),
                     initial_parts=[i + 1 for i in chosen], trace=token)
    return output


def _authorized_guides(*, home, workspace, project, name=None, prefix=None):
    """Recheck the same source and policy for the CLI and optional live section titles."""
    from .manager import Manager
    from .policy import Policy
    from .workspace import WorkspaceView

    view = WorkspaceView(workspace)
    state = view.snapshot("codex")
    if not state["enabled"]:
        raise PermissionError("Codex routing is paused")
    policy = Policy(Manager(home), "codex", workspace=view, project=project)
    policy.rules.update(state["rules"])
    yield from allowed_guides(policy, name=name, prefix=prefix)


def allowed_guides(policy, *, name=None, prefix=None, capabilities=None):
    """Resolve only the original guide, applying current capabilities and policy."""
    from .variants import available
    catalog = policy.catalog
    for skill in catalog.skills:
        if skill.name == "skill-discovery" or (name is not None and skill.name != name):
            continue
        for candidate in catalog.dynamic.get(skill.id, [None]):
            if candidate and candidate[3].get("unavailable"):
                continue
            implementation = catalog.implementation_id(candidate) if candidate else ""
            if prefix and locator(skill.id, implementation) != prefix:
                continue
            if policy(skill).mode != "on_demand":
                raise PermissionError("guide no longer available on demand")
            if candidate:
                if set(candidate[0].variant["requires"]) - available(capabilities):
                    continue
                doc = catalog.read_implementation(candidate, "SKILL.md", None)
            else:
                doc = catalog.read(skill.id, "SKILL.md", None)
            yield reference(skill.id, implementation, doc), doc


def live_titles(name, guide_hash, usage, *, home, workspace, project):
    """Do not log headings or show an updated version as historical evidence."""
    ids = set(usage["initial_parts"])
    ids.update(int(r["part"]) for r in usage["reads"] if r["part"].isdigit())
    for ref, doc in _authorized_guides(name=name, home=home, workspace=workspace, project=project):
        if hashlib.sha256(ref.encode()).digest() != guide_hash:
            continue
        pages = split_guide(body_of(doc["content"]))
        if len(pages) == usage["part_count"]:
            return {str(i): pages[i-1].title for i in sorted(ids) if 1 <= i <= len(pages)}
    return {}


def part_text(doc, part):
    pages = split_guide(body_of(doc["content"]))
    if part.startswith("index"):
        return outline(pages, int(part.partition(":")[2] or "1"), budget=PAGE_BYTES)
    number = int(part)
    if number > len(pages):
        raise ValueError("part number out of range")
    return _safe(excerpt(pages, number-1))


def read_section(token, part, *, home, workspace, project):
    """Accept a pinned Codex guide only. Older unmetered references are still readable."""
    if (not re.fullmatch("[0-9a-f]{40}(?:[0-9a-f]{24})?", token)
            or not re.fullmatch(r"(?:index(?::[1-9][0-9]{0,5})?|[1-9][0-9]{0,5})", part)):
        raise ValueError("expected guide reference and one part number or index")
    for ref, doc in _authorized_guides(prefix=token[:16], home=home, workspace=workspace, project=project):
        if ref != token[:40]:
            raise PermissionError("guide has changed, route again")
        return part_text(doc, part)
    raise PermissionError("no current matching guide, route again")


SCOPED_TOKEN = r"s1-[0-9a-f]{72}"
PART = r"(?:index(?::[1-9][0-9]{0,5})?|[1-9][0-9]{0,5})"


def scoped_token(service, ref, capabilities, nonce):
    """Namespaced content address, not a grant. Recheck authorization on every read."""
    def resolved(path):
        return str(Path(path).expanduser().resolve()) if path else None
    scope = [ref, nonce, service.agent, resolved(service.home), resolved(service.project),
             resolved(service.workspace.root) if service.workspace else None, resolved(service.policy),
             sorted(set(capabilities)) if capabilities is not None else None]
    binding = hashlib.sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest()[:32]
    return "s1-" + ref[:16] + nonce + binding


def section_hint(service, token, capabilities):
    extra = " Supply the same capabilities list." if capabilities is not None else ""
    if service.source in ("mcp", "http"):
        target = "skill_section" if service.source == "mcp" else "POST /v1/section"
        return target + " " + json.dumps(dict(reference=token, part="N"), separators=(",", ":")) + extra
    from .connect import command
    args = [*command(), "section", token, "N", "--agent", service.agent,
            "--home", str(service.home.expanduser().resolve())]
    if service.workspace:
        args.extend(["--workspace", str(service.workspace.root)])
    if service.policy:
        args.extend(["--policy", str(service.policy.expanduser().resolve())])
    for capability in capabilities or []:
        args.extend(["--capability", capability])
    return shlex.join(args)


def scoped_section(service, policy, reference, part, capabilities=None):
    if not re.fullmatch(SCOPED_TOKEN,reference) or not re.fullmatch(PART,part):
        raise ValueError("expected scoped reference and one part number or index")
    for ref, doc in allowed_guides(policy, prefix=reference[3:19], capabilities=capabilities):
        if scoped_token(service, ref, capabilities, reference[19:43]) != reference:
            raise PermissionError("guide or scope changed, route again")
        text = part_text(doc, part)
        return dict(part=part, content=text, bytes=len(text.encode()))
    raise PermissionError("no matching guide in current scope, route again")
