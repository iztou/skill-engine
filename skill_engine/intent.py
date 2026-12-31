"""Opt-in request focus and evidence rules. No model training or per-query state."""
from collections import Counter
from functools import lru_cache
import json
import re

from . import rulebook
from .candidate import INDEPENDENT, NARROWER, simple_text
from .deliverables import browser_operation, constrained_output, feature_head
from .payload import QUOTED_FOLLOWUP
from .request_focus import DATA_HEAD, QUOTED, language_job, list_exercise, quoted_arguments, scope

# Only complete envelopes in the transport position are control events. A user
# can still discuss their tags in prose or attach an independent follow-up.
_CONTROL = re.compile(
    r"^\s*<(send_user_message_question_reply|request_user_input_response|"
    r"tool_result|function_call_output|command_output|user_confirmation)(?:\s[^>]*)?>"
    r".*?</\1>\s*", re.DOTALL,
)
_NON_TASK = {"function_call_output", "tool_result", "send_user_message_question_reply",
             "request_user_input_response", "user_confirmation", "approval_response"}


def user_text(content):
    if isinstance(content, list):
        return "\n".join(filter(None, (
            user_text(x.get("text")) for x in content if isinstance(x, dict)
            and x.get("type") in ("text", "input_text")
        )))
    if not isinstance(content, str):
        return ""
    while match := _CONTROL.match(content):
        content = content[match.end():]
    if content.lstrip().startswith(("{", "[")):
        try:
            value = json.loads(content)
        except (ValueError, RecursionError):
            return content
        records = value if isinstance(value, list) else [value]
        if records and all(isinstance(x, dict) and (
            str(x.get("type")) in _NON_TASK or {"questionItemId", "answer"} <= x.keys()
        ) for x in records):
            return ""
    return content


_CANCEL = re.compile(
    r"(?:^|(?<=[,;。.!?\n]))[^,;。.!?\n]{1,100}?(?:(?:先|暂时|暂|这次|现在|还是)?"
    r"(?:不(?:做|要做|要了|用了|用做|需要|需要做|考虑|弄|处理|管|写|用)|略过|跳过|取消|算了|搁置|暂缓|作罢|撤销|放一放)(?:了|吧)?|"
    r"\s+(?:is |are )?(?:not (?:required|needed|necessary)|cancelled|canceled|on hold))(?=[,;。.!?\n]|$)"
)
_EXTRA_TASK = re.compile(
    r"(?:[。;!?\n]|(?<=[\w\u0002”])\.\s+|,)\s*(?:另外|还要|还有|然后|再请|再帮我|再给|此外|同时|顺便|"
    r"(?:and )?(?:then|also|separately|independently|additionally)\b)[, ]*|"
    r"(?:[。;!?]|\.\s+)\s*(?=(?:再|另|请帮|请为|帮我|还请|并请|审查|评审|起草|部署|编写|整理|检查|生成|找出|指出)|"
    r"(?:for (?:a|my|our) (?:spelling|language|grammar) exercise|"
    r"(?:please |now )?(?:write|produce|build|review|audit|implement|identify|create|draft|send|make|"
    r"configure|deploy|translate|copy|count|repeat|generate|port|design|inspect|check|prepare)\b))"
)


def positive(query, restore=str):
    # Normalize exclusions before retrieval. Negative constraints on procedure
    # ("without stashing", "不用切分支") are evidence, not cancelled goals.
    header = re.split(r"[:\n]", query, maxsplit=1)
    if (len(header) == 2 and not QUOTED_FOLLOWUP.match(header[1])
            and not re.match(r"^\s*\u0001\d+\u0002\s*[;。.!?,]", header[1])
            and (DATA_HEAD.search(header[0]) or
                 re.search(r"以下|下(?:面|列)|如下|原文|following|(?:this|the) (?:line|text|phrase|sentence)", header[0])
                 and literal(restore(header[0])))):
        # A data block can contain many apparent tasks, even cancellations.
        return ""
    q = _CANCEL.sub("", quoted_arguments(scope(query), restore))
    if q != query:
        q = q.strip(" ,;。.!?\n")
    if _EXTRA_TASK.search(q):
        parts = _EXTRA_TASK.split(q, maxsplit=6)
        active = [part for part in parts if not literal(restore(part))]
        if len(active) < len(parts):
            q = " 另外 ".join(active)
    if list_exercise(q):
        return ""
    q = re.sub(r"(?:先|暂时|暂|这次|现在)?不(?:做|用做|考虑|打算做|涉及|准备做|需要做|打算|想做)|"
               r"(?:暂缓|略过|跳过|取消|不要再|不再|免去|请勿)", "不要", q)
    q = re.sub(r"(?:^|(?<=[,;.!?]))\s*(?:no (?!need to\b)|not (?:a |an |the )?)", "skip ", q)
    q = re.sub(r"^(?:这次|先|暂时|现在|请|就|也)?(?:别再|别做|先别)", "不要", q)
    # Explicit background labels can include disabled or unrelated products.
    q = re.sub(r"^(?:.{1,110}(?:只是背景|仅作背景|为主题|作为背景|是背景)|"
               r"(?:背景|context|background)\s*[:：].{1,160}?)[,;。.!?，；]\s*(?=\S)", "", q)
    return q


_CODE = re.compile(r"(?:\b(?:into|to|using|as|in)\s+(?:safe |idiomatic |modern )*rust\b|"
                   r"(?:翻|译|迁移|转换|移植|改写|重写|改)(?:成|为|到|至)\s*rust)")
_HUMAN = re.compile(r"(?:翻译|译成|翻成|译为|转成|翻为|翻到|翻译到).{0,12}?"
                    r"(?:[中英日俄德意法西韩汉阿葡]文|[一-龥]{1,6}语)|"
                    r"\b(?:to|into|in) (?:simplified |traditional )?(?:english|chinese|spanish|"
                    r"french|german|italian|arabic|japanese|portuguese|korean|russian)\b")
_LITERAL = re.compile(
    r"把[“「『\"].{0,12}(?:里的?|中的?)?(?:英文|字母|单词|文字|字符)?(?:全[部都]?)?(?:改|换|转|变)(?:成|为)(?:大写|小写)|"
    r"(?:这个词|这个短语|这个单词|这几个字|这句话).{0,12}(?:含义|是?什么意[思义]|怎么读|怎么理解)|"
    r"\b(?:what does|meaning of|explain the (?:phrase|word))\b.{0,55}[\"‘“'”’]|"
    r"(?:几个|多少|数一?数|统计).{0,14}(?:字母|汉字|字符|个字|单词|标点|字数|字形)|"
    r"(?:字数|字符数|汉字数|单词数).{0,8}(?:统计|多少)|"
    r"只(?:用|需|要|能)?(?:说|回一句|回|答|回答|回复|读出|重复|复述|照抄|抄|原样|返回|输出)\s*[「『“\"'‘]|"
    r"(?:原样|逐字|照原文|照样|大写|小写|倒序|反序|原封不动).{0,10}(?:照抄|列出|抄|输出|重复|返回|复述|重写|打印|转写|回复)|"
    r"(?:加上?|补上|换成|去掉|删掉).{0,5}(?:引号|书名号|括号|句号|标点)|"
    r"只(?:需|要|做)?(?:纠正|改正|校正|替换|修改|改|修正|调整).{0,6}(?:空格|错字|错别字|大小写|缩进|标点)|"
    r"(?:把|请将|只将|将).{0,90}(?:按字典序|按字母序|倒序|逆序|大小写转换|转大写|转小写|大写输出|小写输出)|"
    r"(?:只|仅)(?:要|想|是|需)?(?:翻译|译出|译成|给翻译|提取.{0,6}(?:单词|汉字|首字母))|"
    r"\b(?:how many|count|number of)\b.{0,38}\b(?:letters?|characters?|words?|vowels?|syllables?)\b|"
    r"\b(?:repeat|echo|quote|copy|return|print|output|retype|spell|say|rewrite)\b.{0,45}"
    r"(?:exact(?:ly)?|verbatim|unchanged|in quotes|quotation marks|backwards|word for word|literally)|"
    r"\b(?:repeat|echo|quote|copy|return|print|output|retype|spell|say|rewrite)\b"
    r"\s*(?:(?:the |this )?(?:following |text|phrase|sentence|word|line|string|only))*\s*[:,-]?\s*[\"‘“]|"
    r"\b(?:uppercase|lowercase|upper case|lower case|title case|alphabeti[sz]e|in alphabetical order)\b|"
    r"^(?:please )?(?:just |only )?(?:repeat|echo|spell|translate|recite|say|retype)\b|"
    r"^(?:please )?(?:just |only )?(?:correct|fix|change|adjust|check) (?:only )?(?:the )?"
    r"(?:spelling|punctuation|whitespace|capitalization|indentation)\b"
)


def literal(query):
    if re.match(r"^(?:请|帮我|麻烦|只需|仅需|全部|都|把下[面列](?:内容|文本|这句)?)"
                r"*(?:改|换|变|转)(?:成|为)(?:大写|小写)\s*:", query):
        return True
    if re.match(r"^(?:(?:please|could you|can you|would you|now|just|only|simply) )*"
                r"(?:echo|repeat|quote|retype|recite|translate|copy (?:this |the )?(?:phrase|sentence|string))\b",
                query) and re.search(r"[:\n]|verbatim|word for word", re.split(
                    r"[。!?]|\.\s", query, maxsplit=1)[0]):
        return True
    if constrained_output(QUOTED.sub(" … ", query)):
        return False
    if language_job(query):
        return True
    query = QUOTED.sub("“…”", query)
    # A fact-check can concern the meaning of a quoted word. Look for the
    # governing command outside examples before applying the wording fallback.
    from .request_focus import VERIFY_COMMAND
    if VERIFY_COMMAND.search(query):
        return False
    if re.search(
        r"(?:上限|长度|最多|最少|超过|达到|短于|限[制在]|不得多于|建议|允许).{0,10}(?:多少|几)个?(?:字|字符|词)|"
        r"\bhow many (?:characters|words|letters) (?:can|may|should|are allowed)\b",
        query,
    ) and not re.search(r"“…”|照抄|复述|原样|verbatim|repeat|retype", query):
        return False
    if re.search(r"(?:以下|下面|如下|following).{0,22}(?:标点|缩进|空格|大小写|punctuation|indentation)", query):
        return True
    if re.search(r"(?:插件|脚本|工具|程序|(?:plug-?in|script|tool|app)\b)", query) and re.search(
        r"开发|做[一款个]|创建|搭建|实现|编写|build|develop|create|implement|scaffold", query
    ) and not re.search(r"翻译|译成|翻成|translat|原样|照抄|标点|verbatim|repeat|quotation", query):
        return False
    if _CODE.search(query) and not _HUMAN.search(query) and not re.search(
        r"[「“‘\"'].*?rust.*?[」”’\"']", query
    ):
        return False
    return bool(simple_text(query) or _LITERAL.search(query) or (
        _HUMAN.search(query) and re.search(r"翻[译成为到]|译[成为]|[译翻]文|\btranslat", query)
    ))


@lru_cache(maxsize=2)
def expressions(name):
    data = rulebook.load(name)
    rulebook.validate(data, "patterns")
    return rulebook.patterns(data["patterns"])


def evidence(q, name="evidence"):
    # Retain word boundaries. Concatenating English words turns a subject into
    # an unrelated product. Join only whitespace between CJK characters.
    q = re.sub(r"(?<=[一-龥])\s+(?=[一-龥])", "", q)
    return {key for key, clauses in expressions(name).items()
            if any(all(pattern.search(q) for pattern in clause) for clause in clauses)}


# A synonym can only select an already registered intent in this family.
_ALIASES = {
    "left-cover": "左侧封面", "bidi": "rtl", "entry": "index.html", "art-name": "kebab-case",
    "fresh": "fresh session", "interactive": "keyboard", "preview": "static preview",
    "service-dev": "fastmcp", "ds": "deepseek", "qwen": "qwenwork", "open-design": "opendesign",
    "recipient": "下游",
}


def signal_positions(query):
    """Keep positions in the source string, including localized host aliases."""
    from .variants import mentions
    # The evidence parser permits whitespace between CJK characters. Keep
    # its matching semantics while mapping offsets back to the original text.
    gaps = list(re.finditer(r"(?<=[一-龥])\s+(?=[一-龥])", query))
    text, positions = query, None
    if gaps:
        skipped = {i for match in gaps for i in range(*match.span())}
        positions = [i for i in range(len(query)) if i not in skipped]
        text = "".join(query[i] for i in positions)
    aliases = {}
    for key, clauses in expressions("aliases").items():
        for clause in clauses:
            hits = [p.search(text) for p in clause]
            if all(hits):
                pos = min(hit.start() for hit in hits)
                if positions:
                    pos = positions[pos]
                aliases[key] = min(pos, aliases.get(key, pos))
    # Host-specific setup wins over the generic action "build an MCP server".
    if any(mentions(query, t) for t in ("deepseek", "dsh", "深度求索")) or "ds" in aliases:
        aliases.pop("service-dev", None)
    return {_ALIASES[k]: pos for k, pos in aliases.items()}


def signals(query):
    return set(signal_positions(query))


_NARROW = {
    **NARROWER,
    "dispatching-parallel-agents": {"systematic-debugging", "debugger", "subagent-driven-development", "understand-diff"},
    "executing-plans": {"writing-plans", "project-planner", "verification-before-completion", "handoff", "code-reviewer"},
    "writing-plans": {"project-planner", "brainstorming"},
    "receiving-code-review": {"requesting-code-review", "code-reviewer", "rust-review"},
    "understand-onboard": {"understand"},
    "understand-knowledge": {"understand", "understand-chat", "visualization-expert", "deep-research"},
    "understand-domain": {"understand", "understand-chat", "visualization-expert"},
    "understand-explain": {"understand", "understand-chat"},
    "understand-diff": {"understand", "code-reviewer", "understand-chat", "visualization-expert"},
    "understand-dashboard": {"understand", "understand-chat", "visualization-expert"},
    "understand-chat": {"understand"},
    "vue-testing-best-practices": {"vue", "vue-best-practices", "vitest"},
    "vue-best-practices": {"vue", "technical-writer"},
    "vueuse-functions": {"vue", "pixijs-events", "ego-browser", "vue-testing-best-practices"},
    "vitepress": {"vite", "vue", "technical-writer", "understand-onboard"},
    "nuxt": {"vue", "vueuse-functions"},
    "turborepo": {"understand", "project-planner", "understand-diff"},
    "gpui-kit": {"rust-best-practices", "rust-review"},
    "gpui-kit-design-guides": {"gpui-kit", "receiving-code-review", "code-reviewer", "ux-designer"},
    "pixijs-scene-particle-container": {"pixijs-ticker", "pixijs-scene-container", "pixijs-scene-graphics"},
    "pixijs-accessibility": {"pixijs-scene-dom-container", "pixijs-events"},
    "pixijs-blend-modes": {"pixijs-scene-sprite", "pixijs-color"},
    "pixijs-scene-sprite": {"pixijs-scene-graphics"},
    "pixijs-scene-gif": {"pixijs-scene-sprite", "pixijs-assets"},
    "pixijs-scene-mesh": {"pixijs-events", "pixijs-scene-graphics", "pixijs-math"},
    "pixijs-filters": {"pixijs-math", "pixijs-color"},
    "pixijs-color": {"pixijs-application"},
    "pixijs-performance": NARROWER["pixijs-performance"] | {
        "pixijs-scene-particle-container", "pixijs-assets", "pixijs-ticker", "pixijs-application"},
    "pixijs-migration-v8": {"pixijs-application", "pixijs-assets", "pixijs-events", "pixijs-scene-sprite"},
    "pixijs-scene-dom-container": {"pixijs-scene-container", "pixijs-events", "pixijs-scene-text"},
    "pixijs-scene-core-concepts": {"pixijs-scene-container", "pixijs-scene-graphics"},
    "pixijs-math": {"pixijs-scene-container", "pixijs-events"},
    "pixijs-environments": {"pixijs-application"},
    "pixijs-create": {"pixijs-application"},
    "subagent-driven-development": {"executing-plans", "writing-plans"},
    "test-driven-development": {"ponytail"},
    "handoff": {"debugger", "systematic-debugging", "project-planner", "understand-explain"},
    "create-skill": {"writing-skills", "fact-checker", "editor", "debugger", "systematic-debugging"},
    "ponytail-review": {"code-reviewer", "ponytail", "ponytail-audit"},
    "ponytail-audit": {"code-reviewer", "ponytail", "ponytail-gain"},
    "frontend-design": {"understand-onboard", "web-design-guidelines", "ux-designer", "ego-browser"},
    "plugin-creator": {"meeting-notes", "create-skill", "technical-writer", "receiving-code-review", "handoff",
                       "systematic-debugging", "debugger"},
    "hatch-pet": {"verification-before-completion", "pixijs-scene-sprite", "systematic-debugging", "debugger"},
    "html-ppt-taste-editorial": {"web-prototype", "slidev", "ego-browser"},
    "academic-researcher": {"deep-research", "receiving-code-review"},
    "web-prototype": {"handoff", "web-design-guidelines"},
    "project-planner": {"web-prototype"},
    "editor": {"verification-before-completion"},
    "vercel-react-view-transitions": {"ego-browser", "vercel-react-best-practices"},
    "figma": {"mcp-builder", "ego-browser"},
    "mcp-builder": {"systematic-debugging", "debugger", "technical-writer"},
    "rust-port": {"rust-best-practices", "python-expert"},
    "rust-review": {"rust-best-practices", "code-reviewer", "understand-diff"},
    "vue-router-best-practices": {"vue", "ego-browser"},
}
_DISTINCT = re.compile(r"(?:独立|另一件|还要|再(?:独立|另外|把|给|做|写|为|帮|起草|用|开发)|分开做|各做|两件事)|"
                       r"\b(?:unrelated|another|separate|both|and (?:also )?(?:write|draft|create|build|deploy|review|set up|configure|analy[sz]e))\b")
_MAIL = re.compile(r"(?:写|拟|回|起草|发).{0,22}(?:邮件|一封信)|\b(?:write|draft|compose|send).{0,25}e-?mail\b")
_MINUTES = re.compile(r"(?:纪要|会议记录|meeting (?:minutes|notes)|minutes of|(?:整理|总结).{0,16}(?:要点|待办|决策))")


def independent(query):
    return bool(INDEPENDENT.search(query) or _DISTINCT.search(query))


def alternatives(query):
    return bool(re.search(r"或者|或是|任选|二选一|选一个|还是|[^\s] ?或 ?[^\s]|"
                          r"\b(?:either|or|versus|vs|(?:choose|select|pick) (?:one|between))\b", query))


def named_alternatives(query, names):
    if not alternatives(query) or not all(name in query for name in names):
        return False
    # "red or blue" is a parameter choice. Only an option list containing
    # the requested identifiers can authorize a different suggestion.
    first = min(query.index(n) for n in names)
    last = max(query.index(n) + len(n) for n in names)
    return bool(alternatives(query[first:last]) or re.search(
        r"二选一|任选|选一个|\b(?:choose|select|pick) (?:one|between)\b", query
    ))


def requested_names(query, catalog):
    """Only a known skill name can be an explicit $ invocation."""
    requested = set(re.findall(r"(?<![a-z0-9])\$([a-z][a-z0-9._+-]{0,99})", QUOTED.sub(" ", query)))
    return {name if name in catalog else name.rstrip(".") for name in requested} & catalog


def targets(query, tokens, found, skills):
    """Resolve product/domain evidence even when another, broader rule fired first."""
    from .retrieval import named_intents, norm
    if "$" in query:
        exact = requested_names(query, {norm(s.name) for s in skills})
        if exact:
            return exact
    named = named_intents(skills, query) if not found or "-" in query else set()
    explicit = {n for n in named if n in query}
    if explicit and (not found or re.search(
        r"调用|使用|启用|用\s*[$a-z]|\$[a-z]|\b(?:use|invoke|run|call|load|via)\b", query
    )):
        return explicit
    if not found and named:
        found = named
    if not found:
        found = {norm(s.name) for s in skills if query in (norm(s.name), norm(s.id))}
    names = refine(query, found)
    if "pixi" in query:
        from . import framework_scope
        scoped = framework_scope.refine(query, names)
        if scoped != names:
            names = scoped.intersection(norm(s.name) for s in skills)
    return names or metadata_matches(query, tokens, skills)


_WORKTREE = re.compile(
    r"工作树|工作副本|工作目录|工作区|检出|代码库|仓库|暂存|切(?:换)?分支|分支.{0,9}(?:并行|同时|不动|隔离)|"
    r"\b(?:git|work[ -]?trees?|workspaces?|repository|repo|checkout|working (?:copy|tree|directory)|stash|"
    r"(?:switch|checkout|check out|feature|fix|git) (?:the |to )?branch)\b"
)


def _supporting_roles(query, found):
    """Nouns denoting an input, a parameter or an example are weak domain signals.

    Narrow only if the actual work has its own evidence. The caller applies
    this per clause, before permissions, with names and operator cues retained.
    """
    if len(found) < 2:
        return found
    if "hatch-pet" in found and re.search(r"宠物|精灵表|\b(?:pets?|spritesheets?)\b", query):
        found = found - {"frontend-design"}
    if "pixijs-scene-text" in found and re.search(r"\b(?:bitmaptext|htmltext|splittext)\b", query):
        if not re.search(r"矢量|几何|图形|矩形|圆形|路径|\b(?:shapes?|graphics|geometry|path|rectangles?)\b", query):
            found = found - {"pixijs-scene-graphics"}
    if "pixijs-performance" in found and re.search(
        r"性能分析|性能瓶颈|性能排查|性能测试|\b(?:profile|profiling|bottlenecks?|draw calls?)\b", query
    ) and not re.search(r"坐标|变换矩阵|\b(?:coordinates?|transforms?|matri(?:x|ces))\b", query):
        found = found - {"pixijs-math", "pixijs-core-concepts"}
    if "technical-writer" in found and "pixijs-create" in found and not re.search(
        r"pixi|脚手架|\bscaffold", query
    ):
        found = found - {"pixijs-create"}
    # A module API being designed or reviewed is not a request to document it.
    if found & {"rust-review", "swiftui-pro", "vercel-composition-patterns"} and not re.search(
        r"文档|参考手册|教程|指南|使用说明|\b(?:document\w*|manuals?|tutorials?|readme|guides?|api reference)\b",
        query,
    ):
        found = found - {"technical-writer"}
    if found & {"rust-review", "turborepo"} and not re.search(
        r"工作树|工作副本|切分支|另开分支|\b(?:work[ -]?trees?|branches|checkout|stash)\b", query
    ):
        found = found - {"using-git-worktrees"}
    if "vercel-react-best-practices" in found and re.search(
        r"(?:性能|耗时).{0,10}(?:优化|改进)|\b(?:performance (?:patch|fix|improvements?)|optimi[sz]\w*)\b", query
    ) and not re.search(r"审[查阅]|评审|走查|\b(?:review|audit|inspect)\b", query):
        found = found - {"code-reviewer"}
    if "sprint-planner" in found and re.search(
        r"\b(?:commit to|sprint review|sprint goal|story (?:points?|estimates?))\b", query
    ) and not re.search(r"\b(?:code|patch|diff|pull request|change set|commit [0-9a-f]{5,})\b", query):
        found = found - {"code-reviewer"}
    if "project-planner" in found and re.search(
        r"项目(?:计划|排期|日程|进度)|\bproject (?:plan|roadmap|schedule|timeline)\b", query
    ) and re.search(r"里程碑|负责人|时间表|\bmilestones?\b", query):
        if not re.search(r"提交|代码变动|补丁|\b(?:diff|patch|commit|code changes?|modified files?)\b", query):
            found = found - {"understand-diff"}
        if re.search(r"(?:标明|标出|注明|标注).{0,14}(?:冲刺|迭代).{0,7}(?:日期|时间|日子)", query):
            found = found - {"sprint-planner"}
    if "writing-skills" in found and re.search(
        r"触发|验证新版|修订.{0,20}技能|技能.{0,22}(?:验证|反例)|\b(?:triggers?|skill tests?)\b", query
    ) and not re.search(r"批量|切换预设|启用|停用|禁用|\b(?:enable|disable|presets?)\b", query):
        found = found - {"editor", "manage-skills", "verification-before-completion"}
    if "web-design-guidelines" in found and re.search(r"web interface guidelines|界面规范", query):
        found = found - {"debugger"}
    if "ponytail-debt" in found and re.search(r"台账|注释|ledger|comments?", query):
        found = found - {"ponytail-audit", "ponytail-review", "ponytail"}
    if "ponytail-review" in found and re.search(r"过度|冗余|复杂度|最小替代|over.?engineer|simplif", query):
        found = found - {"understand-diff"}
    if "ponytail-help" in found or "ponytail-gain" in found:
        found = found - {"ponytail"}
    if "vercel-cli-with-tokens" in found:
        found = found - {"deploy-to-vercel"}
    if "frontend-design" in found and re.search(r"动效|首屏|动画库", query) and not re.search(
        r"性能|最佳实践|优化|代码审查|审查代码|performance", query
    ):
        found = found - {"vercel-react-best-practices"}
    if "pixijs-create" in found and re.search(r"模板|脚手架|template|scaffold", query):
        found = found - {"vite"}
    if "vite" in found and "rolldown" in query and "tsdown" not in query:
        found = found - {"tsdown"}
    if "pnpm" in found and not re.search(
        r"报错|堆栈|崩溃|排错|\b(?:error|failing|fails|troubleshoot|debug|stack trace|crash)\b", query
    ):
        found = found - {"debugger"}
    if "using-git-worktrees" in found and re.search(
        r"新建|另开|\b(?:create|set up|open|add)\b.{0,50}\bwork[ -]?tree\b", query
    ) and not re.search(r"合并|收尾|清理|\b(?:merge|cleanup|clean up|finish|wrap up)\b", query):
        found = found - {"finishing-a-development-branch"}
    if "web-prototype" in found and re.match(r"^(?:please )?prototype\b", query):
        found = found - {"ego-browser"}
    if "python-expert" in found and re.search(r"写|实现|编写|开发|\b(?:implement|write|build)\b", query) and not re.search(
        r"解释代码|逐行(?:解|讲|分析)|讲解|\b(?:explain|walk through)\b", query
    ):
        found = found - {"understand-explain"}
    if ("email-drafter" in found and _MAIL.search(query) and not independent(query)
            and re.search(r"\be-?mail\b.{0,45}\b(?:about|regarding|concerning)\b|(?:关于|讨论).{0,32}的邮件", query)):
        found = found - {"meeting-notes"}
    if "rust-review" in found and re.search(r"审查|审阅|评审|\breview\b", query) and not re.search(
        r"崩溃|复现|排查|定位|根因|堆栈|修复|\b(?:debug|reproduce|fix|trace|crash|root cause)\b", query
    ):
        found = found - {"debugger"}
    if "pixijs-blend-modes" in found and re.search(
        r"混合模式|正片叠底|\b(?:blending|blend[ -]?modes?)\b", query
    ) and not re.search(r"滤镜|filter", query):
        found = found - {"pixijs-filters"}
    if head := feature_head(query):
        # A program that produces notes/email is not asking the agent to
        # write those notes. Never infer the carrier just from the feature.
        if "plugin-creator" in found and re.search(r"插件|plug-?in", head):
            found = found - {"data-analyst"}
        if (("python-expert" in found and "python" in head)
                or ("rust-best-practices" in found and "rust" in head)
                or ("mcp-builder" in found and "mcp" in head)
                or ("plugin-creator" in found and re.search(r"插件|plug-?in", head))):
            found = found - {"meeting-notes", "email-drafter", "fact-checker", "code-reviewer",
                             "deploy-to-vercel", "editor", "technical-writer", "sprint-planner",
                             "visualization-expert"}
    if "visualization-expert" in found and found & {"understand", "understand-chat", "pixijs-scene-core-concepts"}:
        if re.search(r"图谱|场景图|\b(?:scene|knowledge|code|dependency|call) graph\b", query) and not re.search(
            r"图表|柱状|折线|饼图|统计图|\b(?:charts?|plot|data visuali[sz]ation|axes)\b", query
        ):
            found = found - {"visualization-expert"}
    if "pnpm" in found and not re.search(
        r"工作区依赖|依赖包|锁文件|安装依赖|\b(?:pnpm|package manager|lockfile|monorepo|dependencies)\b", query
    ) and re.search(r"设计工作区|\bdesign workspace\b", query):
        found = found - {"pnpm"}
    if {"plugin-creator", "mcp-builder"} <= found and re.search(
        r"插件(?:脚手架|目录|清单|包)|包内|子目录|\b(?:plugin (?:folder|layout|directory|manifest)|inside the plugin)\b",
        query
    ) and re.search(r"配置说明|归哪|哪个目录|放在|which (?:directory|folder)|where .{1,18}go\b", query):
        found = found - {"mcp-builder"}
    if found & {"pixijs-create", "vite", "nuxt"} and re.search(
        r"包管理器(?:用|选|指定|设为)|\b(?:using|with) pnpm\b|\bpnpm (?:create|as (?:the|my) package manager)\b", query
    ) and not re.search(r"锁文件|依赖|工作区|配置.{0,8}pnpm|\b(?:lockfile|workspace|dependencies|configure pnpm)\b", query):
        found = found - {"pnpm"}
    if "fact-checker" in found and found & {"vitest", "vue-testing-best-practices", "test-driven-development"}:
        if re.search(r"断言|单元测试|组件测试|test utils|\b(?:assertions?|unit tests?|expect)\b", query) and not re.search(
            r"求证|核实|查证|谣言|说法|事实|\b(?:claims?|rumou?rs?|fact[ -]?check)\b", query
        ):
            found = found - {"fact-checker"}
    if "web-design-guidelines" in found and re.search(
        r"(?:网页|界面|前端|网站|ui).{0,10}(?:设计规范|无障碍规范|可访问性规范)|"
        r"\b(?:web interface guidelines|accessibility guidelines|wcag)\b", query
    ) and not re.search(r"安全性|代码质量|并发|漏洞|code quality|security|race conditions?", query):
        found = found - {"code-reviewer"}
    if "subagent-driven-development" in found and re.search(
        r"逐[项个条]|每[项步]|一个个|一项项|通过才|\b(?:each task|one at a time|per task|before (?:continuing|moving on))\b",
        query
    ) and re.search(r"当前会话|子代理|子智能体|sub[ -]?agent|current session", query):
        found = found - {"dispatching-parallel-agents", "code-reviewer", "requesting-code-review"}
    if "pixijs-scene-mesh" in found and not re.search(
        r"网格|顶点|三角面|mesh|vertex|vertices|uv坐标|ropegeometry|simpleplane", query
    ):
        # A space removed by older candidate rules can create "mesh"
        # across unrelated English words.
        found = found - {"pixijs-scene-mesh"}
    if "pixijs-math" in found and re.search(r"多边形|polygon", query) and re.search(
        r"内外|包含|是否在|\b(?:contains|inside|outside|containment)\b", query
    ) and not re.search(r"网格|三角面|mesh|uv坐标|\b(?:texture|triangles?|uvs?)\b", query):
        found = found - {"pixijs-scene-mesh", "pixijs-scene-graphics"}
    if "pixijs-ticker" in found and re.search(r"ticker|delta(?:ms|time)|时间步长|帧回调", query) and not re.search(
        r"优化|瓶颈|掉帧|卡顿|性能|\b(?:profil\w*|optimi[zs]\w*|frame drops?|performance|bottleneck)\b", query
    ):
        found = found - {"pixijs-performance"}
    return found


def _plan_requested(query):
    """The person who will follow the requested plan can be somebody else."""
    return bool(re.search(
        r"(?:列|写|制定|拟|拆|分解|拆解|整理|做).{0,20}(?:实现|实施|编码|开发)计划|"
        r"\b(?:draft|write|prepare|create|outline|develop|lay out|sketch|draw up|devise)\b"
        r".{0,36}(?:implementation|coding) plan", query
    ) and not re.search(r"(?:按|执行|落实)(?:现有|已有|这份|该)|\b(?:execute|follow) (?:the|this|our)\b", query))


def refine(query, found):
    from .request_roles import narrow
    found = narrow(query, found)
    # An example in a catalog lookup is not permission to run it.
    if "skill-discovery" in found and not independent(query) and re.search(
        r"配套题库|现成技能|(?:本机|电脑|本地).{0,20}(?:技能|课程资源|工具)|"
        r"\b(?:local|installed) (?:skills?|tools?|resources?)\b", query
    ):
        return {"skill-discovery"}
    if "understand-onboard" in found and re.search(
        r"新人|新同事|上手|入职|\b(?:new (?:hires?|engineers?|joiners?)|onboarding|newcomers?)\b", query
    ) and not re.search(r"\b(?:next (?:chat|session)|explain (?:this|the) (?:file|function))\b|下一(?:次|个)会话|解释这", query):
        found = found - {"handoff", "understand-explain"}
    if "technical-writer" in found and re.search(
        r"\bas (?:an? )?(?:examples?|samples?) (?:for|in|inside) (?:an? |the |our )?", query
    ) and not independent(query):
        found = found - {"python-expert", "data-analyst", "rust-best-practices"}
    if "deploy-to-vercel" in found and re.search(r"\bvercel (?:preview|deployment)\b", query):
        found = found - {"finishing-a-development-branch"}
    if "plugin-creator" in found and re.search(
        r"(?:想法|点子|方案|构想).{0,10}(?:开发|制作|实现|做|打包)成插件", query
    ):
        found = found - {"brainstorming"}
    if "create-skill" in found and re.search(
        r"(?:新建|创建|搭建|制作|开发).{0,16}技能|\b(?:build|create|scaffold) .{0,14}skill\b", query
    ) and not re.search(r"纪要|会议记录|会议总结|会议笔记|\b(?:meeting (?:minutes|notes)|transcript)\b", query):
        found = found - {"meeting-notes"}
    if "receiving-code-review" in found:
        from .obligations import review_of_report
        if review_of_report(query):
            found = found - {"receiving-code-review"}
    # A preview request is not a request for review. Match the word, not
    # the suffix of the destination (e.g. "requests to the preview API").
    if "requesting-code-review" in found and "preview" in query and not re.search(
            r"评审|审查|审阅|\breview(?:ers?|s|ing)?\b", query):
        found = found - {"requesting-code-review"}
    if found & {"vercel-composition-patterns", "pixijs-scene-dom-container", "understand-dashboard"}:
        if not re.search(r"自动化|浏览器里|截图|访问网址|\b(?:navigate to|visit|screenshot|automate)\b", query):
            found = found - {"ego-browser"}
    if "deep-research" in found and not re.search(
            r"论文|文献|期刊|学术|\b(?:academic|studies|papers?|journals?|literature|peer.reviewed)\b", query
    ) and re.search(r"新闻|市政|报道|政府|\b(?:news|municipal|newspapers?|government|reporting)\b", query):
        found = found - {"academic-researcher"}
    if "writing-plans" in found and _plan_requested(query):
        found = found - {"executing-plans"}
    if "decision-helper" in found and re.search(
        r"选(?:择)?哪(?:一)?(?:层|种传输|个(?:文件|目录|入口|路径))|\bwhich (?:file|directory|path|entry point)\b", query
    ) and not re.search(r"利弊|加权|标准|成本|矩阵|trade.off|criteria|matrix|costs?", query):
        found = found - {"decision-helper"}
    if "frontend-design" in found and re.search(r"邀请[函信]?(?:网页|页|网站)|\binvitation (?:page|website)\b", query):
        found = found - {"email-drafter"}
    if {"web-prototype", "ego-browser"} <= found and browser_operation(query):
        found = found - {"web-prototype"}
    elif "web-prototype" in found and re.search(
        r"(?:网页|页面|网站|web).{0,6}原型|\b(?:(?:web|html) prototype|prototyping|"
        r"(?:single|self[ -]contained|standalone|one) html (?:file|page))\b", query
    ):
        found = found - {"ego-browser"}
        # In "an HTML prototype of the checkout flow" the flow is the
        # subject of the artifact. A separate sketch still has its own scope.
        if "ux-designer" in found and re.search(
            r"\b(?:web|html) prototype(?: in [a-z0-9_-]+\.html)? "
            r"(?:of|for|showing|covering|depicting) [^,;。.!?\n]{0,65}\b(?:flow|journey|screens?)\b", query
        ) and not re.search(r"\b(?:and|also|then|separately) (?:sketch|design|map|outline|draw)\b", query):
            found = found - {"ux-designer"}
    if "ponytail" in found and re.search(r"浏览器自带|原生方案|\b(?:browser gives|native html|browser provides)\b",query):
        found = found - {"ego-browser"}
    if "deploy-to-vercel" in found and re.search(
        r"(?:给|发|返回|提供|交付).{0,26}(?:链接|地址|网址|url)|"
        r"\b(?:return|send|share|give|provide)\b.{0,42}\b(?:link|url)\b", query
    ):
        found = found - {"ego-browser"}
    if "decision-helper" in found and re.search(r"加权决策|决策矩阵|weighted (?:decision|matrix)", query):
        found = found - {"meeting-notes"}
    if "systematic-debugging" in found and re.search(
        r"系统(?:性|化)?(?:调试|排障|排查)|分层|最小复现|排障流程|\b(?:systematic|methodical|hypotheses|reproducible)\b",query
    ):
        found = found - {"debugger"}
    if "systematic-debugging" in found and "debugger" in found and not re.search(
        r"系统(?:化|性)?(?:定位|调试|排障|排查)|分层|假设|先别修|不要先改|最小复现|排障流程|"
        r"\b(?:methodical|hypotheses|reproducible|before (?:changing|patching|fixing|proposing)|systematic)\b", query
    ) and re.search(r"日志|堆栈|报错|崩溃|调试|\b(?:debug|crash\w*|stack ?trace|logs?|debugging)\b", query):
        found = found - {"systematic-debugging"}
    if "finishing-a-development-branch" in found and re.search(
        r"收尾|处置分支|删除分支|留着分支|保留分支|(?:cleanup|keep|discard) (?:the |this )?branch", query
    ):
        found = found - {"requesting-code-review"}
    if "figma" in found and not re.search(
        r"(?:打开|读取|检查|分析|更新|修改|提取).{0,12}figma|figma\.com/|"
        r"\b(?:open(?! design\b)|inspect|read|update) .{0,20}figma",
        query,
    ):
        if ("frontend-design" in found and re.search(r"源自|来源|来自|from figma", query)
                or "handoff" in found and re.search(r"交给下游|下游交付|交还|回写|回传原|导出历史|下游应用|export history", query)):
            found = found - {"figma"}
    if "web-design-guidelines" in found and re.search(
        r"页面|网站|网页|界面规范|\b(?:web|website|ui|interface) (?:ui|audit|guidelines?|review|compliance)\b",query
    ):
        found = found - {"digital-eguide"}
    if "project-planner" in found and re.search(r"项目计划|项目里程碑|项目排期|project (?:schedule|plan|roadmap)",query):
        found = found - {"data-analyst", "visualization-expert"}
        if re.search(r"里程碑|负责人|交付日期|\b(?:milestones?|dependencies|owners?|deadlines?)\b", query):
            found = found - {"content-creator"}
            if re.search(r"项目计划.{0,15}(?:用于|关于)|\bproject plan for (?:writing|updating|revising|creating)\b", query):
                found = found - {"technical-writer"}
    if "ponytail-debt" in found and re.search(r"注释|源码|\b(?:comments?|codebase|ledger|source code)\b", query):
        found = found - {"deep-research"}
    if {"vue", "vue-best-practices"} <= found and re.search(
        r"双向绑定|define(?:props|model|emits)|v-model|script setup|组合式|响应式", query
    ) and not re.search(
        r"类型|最佳实践|规范|检查|严格|typescript|vue-tsc|volar|\b(?:typed?|best practices|strict|review)\b", query
    ):
        found = found - {"vue-best-practices"}
    if "understand-chat" in found and re.search(
        r"(?:利用|基于|用|据|查阅).{0,18}(?:已[有经]|现有|生成的).{0,16}图谱|"
        r"\b(?:using|from|query|search) (?:the |our )?(?:existing|generated|current)\b", query
    ):
        found = found - {"understand"}
    elif "understand" in found and re.search(
        r"(?:构建|生成|建立|创建|绘制|分析成|整理成|转换成).{0,16}图谱|"
        r"\b(?:create|generate|build|construct)\b.{0,55}\bknowledge graph\b",query
    ):
        found = found - {"understand-chat"}
    if "pixijs-migration-v8" in found and not re.search(
        r"迁[移到至]|升[级到至]|旧版|[七7]版|v7|过渡|migrat|upgrad|port from|previous version",query
    ):
        found = found - {"pixijs-migration-v8"}
    if "pixijs-migration-v8" in found:
        found = found - {"pixijs-scene-graphics"}
        if re.search(r"坐标.{0,5}(?:不变|别变|照旧)|(?:保留|沿用).{0,7}坐标|keep .{0,20}coordinates unchanged", query):
            found = found - {"pixijs-math"}
    if "pixijs-scene-particle-container" in found:
        found = found - {"pixijs-math"}
    if "pixijs-custom-rendering" in found and re.search(r"着色器|片元|shader|uniforms?", query):
        found = found - {"pixijs-scene-mesh", "pixijs-events"}
    if "content-writer" in found and re.search(r"根据(?:上述|前面|刚才|这个)?核查(?:结果|结论)",query):
        found = found - {"fact-checker"}
    if "pinia" in found and re.search(r"definestore|storetorefs|createpinia", query):
        found = found - {"content-writer", "editor"}
    if "nuxt" in found and re.search(r"nitro|nuxt|(?:useasyncdata|ssr|server).{0,60}usefetch", query):
        found = found - {"vueuse-functions"}
    if "unocss" in found and re.search(r"uno\.config|preseticons|presetwind", query):
        found = found - {"manage-skills"}
    if "understand-onboard" in found and re.search(r"新人|入职|新同事|新成员|onboard|new (?:team member|developer|hire)", query):
        found = found - {"technical-writer", "systematic-debugging", "debugger"}
    if "sprint-planner" in found and re.search(r"冲刺规划|迭代排期|sprint plan",query) and re.search(
        r"的团队|小组在|team (?:developing|building|working)",query
    ):
        found = found - {"plugin-creator", "frontend-design"}
    if "strategy-advisor" in found and re.search(r"\bswot\b|战略分析|经营策略", query):
        found = found - {"frontend-design", "project-planner"}
    if "understand-explain" in found and re.search(r"\w+\.\w{2,5}\b", query):
        found = found - {"project-planner"}
    if "verification-before-completion" in found and re.search(
        r"测试|重跑|复验|\b(?:tests?|release checks?|rerun|re-run)\b", query
    ) and not re.search(r"事实|来源|谣言|\b(?:news|source|rumor|fact[ -]?check)\b", query):
        found = found - {"fact-checker"}
    if "pixijs-scene-graphics" in found and re.search(r"矢量|绘制|填充|描边|\b(?:draw|cut|fill|stroke|vector)\b", query):
        found = found - {"pixijs-math"}
    if {"code-reviewer", "understand-diff"} <= found and re.search(
        r"\b(?:which|what|map|list|show|identify|trace)\b.{0,72}\b(?:affected|impacted|touched|affects?)\b",
        query,
    ) and not re.search(r"\b(?:review (?:this|the|our)|risks?|audit|critique)\b", query):
        found = found - {"code-reviewer"}
    if "code-reviewer" in found and re.search(
        r"审查|评审|走查|\b(?:review|audit|critique)\b", query
    ) and not re.search(r"影响面|波及|图谱|调用[方链]|\b(?:graph|impacted|impact|callers?|blast radius)\b", query):
        found = found - {"understand-diff"}
    if "plugin-creator" in found and not re.search(r"mcp|模型上下文协议|model context protocol", query):
        found = found - {"mcp-builder"}
    if "understand-domain" in found and not re.search(
        r"上手|入门|阅读路线|入职|新人指南|第一周|onboard|new hire|getting started", query
    ):
        found = found - {"understand-onboard"}
    if "requesting-code-review" in found and re.search(
        r"发起|请求.{0,10}(?:审查|评审|审阅)|(?:请|安排|邀请|找).{0,12}独立.{0,5}(?:评审|审查|审阅)|邀请|"
        r"\b(?<!pull )(?:request|arrange|initiate|ask for|organize|invite|assign|commission)\b", query
    ):
        found = found - {"receiving-code-review"}
    if "understand-explain" in found and re.search(
        r"详解|吃透|深挖|读懂|解读|逐行|\b(?:deep dive|walk me through|explain)\b", query
    ) and not re.search(r"变更|提交|影响面|差异|\b(?:diff|patch|impact|commit)\b", query):
        found = found - {"understand-diff"}
    if "slidev" in found and re.search(r"slides\.md|v-click|slidev", query):
        found = found - {"academic-researcher"}
    if "pixijs-scene-sprite" in found and re.search(r"九宫格|九切片|nine[ -]?slice", query):
        found = found - {"pixijs-scene-text"}
    if "pixijs-ticker" in found and re.search(r"ticker|时间步长|帧回调", query) and not re.search(
        r"事件|拖动|点击|指针捕获|触摸|pointer|listener|\bevents?\b", query
    ):
        found = found - {"pixijs-events"}
    if "deploy-to-vercel" in found and "vercel-cli-with-tokens" in found:
        if re.search(r"命令行|令牌|环境变量|凭据|授权|\b(?:cli|token|credentials?|environment variables?)\b", query):
            found = found - {"deploy-to-vercel"}
        else:
            found = found - {"vercel-cli-with-tokens"}
    if "technical-writer" in found and re.search(r"手册|指南|文档|教程|\b(?:guides?|manual|runbook|tutorials?)\b", query):
        found = found - {"systematic-debugging", "debugger"}
    if "editor" in found and re.search(r"校对|校订|校稿|审校|proofread|copy[ -]?edit", query):
        found = found - {"digital-eguide", "technical-writer", "content-writer", "content-creator"}
    if "using-git-worktrees" in found and not _WORKTREE.search(query):
        found = found - {"using-git-worktrees"}
    if "understand-diff" in found and not re.search(
        r"代码|补丁|模块|提交|接口|仓库|文件|图谱|改动|影响面|依赖|变更.{0,18}(?:影响|波及)|"
        r"\b(?:diffs?|git|patch|code|changed files?|commits?|repos?|modules?|changeset|"
        r"dependencies|callers?|graph|blast radius|impact|regressions?)\b", query
    ):
        found = found - {"understand-diff"}
    if "deep-research" in found and re.search(
        r"^(?:please )?(?:research|investigate|survey|explore|compare|analy[sz]e)\b|^(?:请)?(?:调研|研究|调查)", query
    ) and re.search(r"交叉(?:引用|验证|比较)|\bcross[ -]?check\b", query):
        found = found - {"fact-checker"}
    if "receiving-code-review" in found and re.search(
        r"(?:评审|审查|审阅)(?:人|者)?的?(?:意见|建议|反馈)", query
    ):
        found = found - {"fact-checker"}
    if "fact-checker" in found and re.search(r"核实|核查|查证|求证|辟谣|fact[ -]?check", query):
        found = found - {"deep-research", "verification-before-completion"}
    elif "fact-checker" in found and found & {"code-reviewer", "rust-review"}:
        found = found - {"fact-checker"}
    if "meeting-notes" in found and re.search(r"\bminutes\b|会议纪要", query):
        found = found - {"understand-diff"}
    if "visualization-expert" in found:
        if re.search(r"\bplot (?:id|number|of land|twist|point|outline)\b", query):
            found = found - {"visualization-expert"}
        elif re.search(r"图[和与]|横[纵轴]|纵轴|误导|选.{0,5}图|挑.{0,6}图|哪[种类个].{0,7}图|which chart|axes|mislead", query):
            found = found - {"html-ppt-taste-editorial", "data-analyst", "decision-helper"}
    if "pixijs-performance" in found and re.search(
        r"慢动作|slow[ -]motion|(?:slowly|smoothly|gradually)\b",query
    ) and not re.search(r"性能|优化|卡顿|performance|optim[ia]|drops? (?:in )?fps",query):
        found = found - {"pixijs-performance"}
    if "pixijs-scene-text" in found and re.search(r"\b(?:htmltext|bitmaptext|splittext)\b", query):
        found = found - {"pixijs-scene-dom-container", "pixijs-application"}
        if not re.search(r"ticker|delta(?:ms|time)|回调|时间步长|\b(?:callback|time step)\b", query):
            found = found - {"pixijs-ticker"}
        if re.search(r"字形图集|字体图集|(?:font|glyph) atlas", query):
            found = found - {"pixijs-assets"}
    if "mcp-builder" in found and "model context protocol" in query:
        found = found - {"modeldial"}
    if "handoff" in found and re.search(r"(?:in|into) (?:a |this )?(?:fresh|new) session", query) and not re.search(
        r"handoff|hand.?over|write|document|notes?|prepare|capture|summari[sz]e|leave", query
    ):
        found = found - {"handoff"}
    if "pinia" in found and not re.search(r"pinia|definestore|storetorefs|\$patch|\$subscribe|状态(?:管理|库|存储|持久化)|state management|\bstore\b", query):
        found = found - {"pinia"}
    if "deploy-to-vercel" in found and re.search(r"preview (?:url|link) for|预览链接.{0,10}用于", query):
        found = found - {"ux-designer"}
    if "pixijs-scene-container" in found and not re.search(
        r"事件|点击|拖[动拽]|鼠标|冒泡|触摸|pointer|click|drag|events?|hitarea", query
    ):
        found = found - {"pixijs-events"}
    if "brainstorming" in found and "点子" in query and not re.search(
        r"产品|需求|创意|项目|软件|方案|功能|头脑风暴|脑暴|发散|设计|开发|应用", query
    ):
        found = found - {"brainstorming"}
    if "writing-plans" in found and "验证" in query and not re.search(r"核[对实查]|求证|查证|说法|传闻|是否属实", query):
        found = found - {"fact-checker"}
    found = _supporting_roles(query, found)
    if "dispatching-parallel-agents" in found and re.search(r"分|并行|parallel|dispatch", query):
        found = found - _NARROW["dispatching-parallel-agents"]
    if len(found) < 2:
        return found
    if not independent(query):
        if "email-drafter" in found and _MAIL.search(query) and not _MINUTES.search(query):
            return {"email-drafter"}
        if "meeting-notes" in found and _MINUTES.search(query) and not _MAIL.search(query):
            return {"meeting-notes"}
    if "vue-testing-best-practices" in found:
        from .framework_scope import vue_scope
        found = vue_scope(query, found)
    return specific(found)


def specific(found):
    """Remove broader interpretations of one outcome, independently of clause syntax."""
    remaining = set(found)
    for key in found:
        remaining.difference_update(_NARROW.get(key, ()))
    return remaining or found


def secondary_roles(query, intents, vote, *, semantic_only):
    """Which *additional* predictions still need a policy check?

    A request to assess submitted Rust code can describe an implementation
    proposal verbatim. Require both a single explicit review and model support
    for that review before treating generic implementation as context. Never
    relax a direct request, a semantic fallback, or an unrelated prediction.
    """
    from .obligations import review_of_report
    roles = set(vote.plausible(semantic_only=semantic_only)) - intents
    if (not semantic_only and intents == {"rust-review"} and vote.runner_up in intents
            and vote.second >= .17 and "rust-best-practices" in roles
            and "rust-best-practices" not in query and review_of_report(query)):
        roles.discard("rust-best-practices")
    return roles


_ACTION = re.compile(r"分析|检查|打开|配置|生成|修复|优化|创建|排查|对比|整理|查[询找看]|采集|导[入出]|"
                     r"\b(?:analy[sz]e|check|open|configure|generate|fix|optimi[sz]e|build|create|"
                     r"inspect|compare|diagnose|extract|collect|export|import|plot|convert|audit|review)\b")
_STOP = frozenset("about after from before these their across which guide using following please with your into "
                  "file files data analyze check then should report prepare create build output review this "
                  "that make over request when need others write help tool tools skill skills".split())


def metadata_matches(query, tokens, skills):
    """High-precision fallback for new libraries. Require two rare domain words, not a lone verb."""
    if not _ACTION.search(query):
        return set()
    from .retrieval import norm, terms
    words = {t for t in tokens - _STOP if len(t) >= 4 and t.isascii() and not t.isnumeric()}
    if len(words) < 2:
        return set()
    coverage = {}
    freq = Counter()
    for skill in skills:
        if skill.name == "skill-discovery":
            continue
        common = words & terms(" ".join([skill.name, skill.description, *skill.tags]))
        if common:
            coverage[norm(skill.name)] = common
            freq.update(common)
    return {name for name, common in coverage.items()
            if len(common) >= 2 and sum(freq[w] == 1 for w in common) >= 2}


def minimum(name, query):
    # Creative and communication examples have high cosine even for everyday
    # conversation. Require a domain cue or stronger semantic support.
    if name == "receiving-code-review" and not re.search(
        r"审查人|评审人|审阅者|回复|回应|反馈|采纳|反驳|收到|别人|他人|"
        r"\b(?:reviewers?|comments?|feedback|received|respond|reply|suggestions?|push back)\b", query
    ):
        return 0.68
    if name == "executing-plans" and (_plan_requested(query) or not re.search(
        r"执行|照着|照此|落地|实施|按.{0,15}(?:做|实现|推进)|"
        r"\b(?:execute|implement|apply|carry out|follow|work through|start|resume)\b", query
    )):
        return 0.68
    if name == "rust-review" and not re.search(
        r"审[查阅核]|评审|走查|检查|\b(?:review|inspect|audit|critique|look over|check)\b", query
    ):
        return 0.68
    if name == "brainstorming" and not re.search(r"产品|方案|需求|项目|设计|product|feature|design|concept", query):
        return 0.68
    if name == "email-drafter" and not re.search(r"邮件|封信|回信|函|电邮|e-?mail|letter|inbox|reply", query):
        return 0.68
    if name == "meeting-notes" and not re.search(
        r"开会|会议|例会|会后|录音|速记|纪要|记录|讨论|转写|发言|逐字稿|待办|决定|决议|行动项|"
        r"\b(?:meeting|notes|minutes|transcript|call|discussion|recording|action items?|decisions?|recap)\b", query
    ):
        return 0.68
    if name == "sprint-planner" and not re.search(
        r"冲刺|迭代|排期|团队|排进|工时|人天|估点|sprint|backlog|story points?|agile|velocity|team capacity", query
    ):
        return 0.70
    if name == "editor" and not re.search(
        r"稿|编辑|润色|改写|校对|审校|修改|修订|文字工作|\b(?:edit\w*|copyedit\w*|proofread\w*|prose|article|draft|polish|revise)\b",
        query,
    ):
        return 0.68
    if name == "verification-before-completion" and not re.search(
        r"完工|验证|验收|声称|交付|宣称|测试|检查|\b(?:verif\w+|tests?|finish\w*|complet\w+|claim\w*|release)\b",query
    ):
        return 0.68
    if name == "using-git-worktrees" and not _WORKTREE.search(query):
        return 0.68
    return 0.48
