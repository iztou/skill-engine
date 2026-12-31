"""Bounded deliverable recognition. A clause boundary alone never grants a second read."""
from dataclasses import dataclass
from functools import lru_cache
import re

from . import coordination, obligations, task_model, variants
from .intent import alternatives, literal, minimum, signal_positions, specific
from .relations import ACTION as _ACTION
from .request_focus import mask, scope
from .retrieval import norm, positive_request, query_parts, text_only

MAX_TASKS = 4
_NEW_TASK = (
    r",\s*(?=(?:(?:还|也)(?:想|希望|打算)(?:再|请|把|将|用|给|写|在|做|为|帮|创建|实现)|"
    r"[^,;。.!?\n]{1,30}(?:也请|另(?:建|配|做|写|搭|开发|实现|设计))))"
)
_SHIFT = (
    r",\s*(?=(?:另一个|另一边|另有|同时还|那边|这边|除此以外|至于|"
    r"再(?:根据|依据|按照|据此)|[给为][^,;。.!?\n]{1,16}(?:小组|组|团队|客户|组员|同事)(?:用|在|把|将|写|起草|做|建|配|搭|实现|开)|"
    r"[^,;。.!?\n]{1,30}(?:也(?:请|帮|需要|得|想|交给)|另(?:请|写|做)|请(?:用|为|给|帮)|这边用|那边用)|"
    r"(?:在(?:那里|其中|里面|这里)|在该(?:分支|目录|环境)中?)(?=把|将|再|做|写|实现|审查|检查|开发|部署)|"
    r"[\u3400-\u9fff]{1,8}(?:那边|这边|那一块|这块|这一端|方面|那一项|侧用|侧请|端(?:另|请|帮|麻烦|用|要|检查|审查|优化))|"
    r"(?:as for|while you(?:'re| are) at it|for (?:the )?(?:other|next|another)|"
    r"on the (?:other|second)|in (?:a |the )?(?:second|different|separate))\b))"
)
_BOUNDARY = re.compile(
    r"\bplus (?=(?:an? (?:separate|independent)|another|also|please|write|draft|make|create|review|build)\b)|"
    r"(?:^|(?<=[,;。!?\n]))\s*(?:[1-9][.)、]\s*|[•*-]\s+|第[一二三四1-4][项步件][,:]?|"
    r"(?:另一|还有)(?:项|份|件事|个任务|个需求|个问题)?|也(?=请|给|帮|要|把|为|写|做|得)|"
    r"(?:also|independently|separately|secondly|additionally|meanwhile|in parallel)\b)[,:\s]*|"
    r"[\s,;。.!?]{0,8}(?:之后再|紧?接着|另(?:一件事|一个任务|外|行)|还(?:请|需|要)|随后|然后|再(?:独立|单独)|"
    r"此外|并且|同时(?!间|期|刻|段|区|点|长)|又要|顺便|并(?=把|给|写|做|为|帮|用|将|整理|起草|生成|部署|分析|制作|设计|让)|"
    r"(?:再|另)(?=把|给|写|做|为|帮|用|去|将|整理|起草|生成|部署|分析|制作|设计|请|建|查|创建|修|改|开发|实现|评|导|配置|加|按|调|启动|安排|校对|润色)|"
    r"以及(?=再|写|做|把|给|独立|为|帮|准备)|"
    r"\b(?:and (?:then|also|independently|separately)|as well as|in addition|besides that|next task|then)\b|"
    r"\band (?=(?:a(?:n|nother)? (?:separate|unrelated|independent|analysis|review|plan|guide|report)|another|"
    r"(?:use|write|draft|prepare|send|compose|deploy|port|implement|review|design|document|summari[sz]e|"
    r"create|develop|build|set up|generate|plan|inspect|make|scaffold|configure|analy[sz]e|check|"
    r"fix|wire|export|migrate|import|open|compare|translate|publish|design|convert|summari[sz]e|"
    r"produce|add|organize|update|give|map|run|audit|test|research|help|show|adjust|look up|retrieve|fetch)\b)))"
    r"[\s,:]*|[;\n。!?]+|(?<=[a-z0-9])\.\s+(?=\S)|"
    r"(?:,\s*(?:and\s+)?|\band\s+|、)(?=\$?[a-z0-9]+(?:-[a-z0-9]+)+(?:\s+for\b|[ ,。;]|$))|"
    + _NEW_TASK + "|" + _SHIFT
)
_BACKGROUND = re.compile(r"主题(?!配置|色|样式|变量|组件|文件|包)|背景|关于|涉及|讨论的|提到了|"
                         r"(?:^|\s)(?:about|regarding|mentioning|discussing)\b")
_ALTERNATIVE = re.compile(r"或者|或是|还是|任选|哪[个种款]|二选一|选一个|两者之一|/|或|\b(?:either|or|versus|vs|choose|which)\b")
_PLURAL = re.compile(
    r"两[套份个边款类种项]|各[自做写来给出要建创产生成一]?|都(?:要|导入|迁|做|需要|给)|一份.{0,24}一份|"
    r"分别|同时|另[个一]|以及|还有|另存|再(?:迁|导|做|为|加|写)|也(?:一样|迁|导|要|来)|同样|和|与|、|外加|[+&]|"
    r"\b(?:and|plus|then|too|also|both|each|two|twice|separate|another|respectively|a different|the second)\b"
)
_EXPLICIT = re.compile(
    r"再按(?:照)?[^。,;!?]{0,22}(?:审|评估|走查|检查|重做)|"
    r"并让[^。,;!?]{0,10}(?:用户|读者|同事|团队|管理员)(?:也|可以|能|使用|用)|"
    r"单独(?:按|依据|根据|对|为|审核|审查|制作|写|提交|建|做)|\b(?:standalone|stand-alone) (?:record|report|list|audit)\b|"
    r"\bfor (?:an? |the )?(?:different|separate|second|other|unrelated) (?:client|audience|team|project|group|customer)\b|"
    r"独立|(?<=[,;。!?])另一|另写|另做|另给|两件|分开|两个任务|第[二三四2-4]项|分别|还要|然后|随后|"
    r"还有|还缺|也(?:得|要|给|请|帮|把)|再(?:用|修|给|把|为|改|实现|根据|依据|按照|据此)|"
    r"\b(?:then|also|separate|independent|unrelated|another (?:task|request|question)|second task|and (?:prepare|draft|write|review|deploy|export))\b")
_SENTENCE = re.compile(r"[;\n。!?]+|(?<=[a-z0-9])\.\s+")
_CHAIN_CUT = re.compile(
    _SENTENCE.pattern + r"|,\s*(?=(?:再|最后|然后|同时|另[给外写做]|还要|此外|接着))|"
    r"\band (?:then |also )?(?=(?:write|draft|build|create|develop|review|publish|prepare|deploy|design|audit)\b)"
)
_MORE = re.compile(r"另|还(?:要|需|请)|再(?:为|做|给|把|将)|也(?:做|给|要|生成)|"
                   r"\b(?:also|another|additionally|then|too|in addition)\b")
_EITHER = re.compile(r"任选|二选一|选一个|选哪个|两者之一|\b(?:either|choose|which one|only one)\b")
_OPTION_LIST = re.compile(
    r"任选|二选一|只选一个|两者之一|[;\n。]\s*(?:或者|或是|还是|或|or\b)|"
    r"\b(?:choose|select|pick)\s+(?:(?:just|only|exactly)\s+)?(?:one|between)\b"
)
_SELECT_INPUT = re.compile(
    r"\b(?:suggestions?|results?|matches|options|items|dropdown|listbox|menu|rows?)\b"
    r"\s*,?\s*(?:then )?(?:choose|pick|select) one(?: of them)?"
    r"(?=,? (?:and |then |and then )?(?:assert|expect|verify|check)\b)"
)
_CHECK_RESULT = re.compile(
    r"^(?:核验|核对|校验|验证)(?:该|这些|其|刚才的)?(?:结果|估计|输出|数值)|"
    r"^(?:check|verify|validate|cross-check) (?:the|these|those|its|your) (?:estimates?|results?|output|figures?)\b"
)
_SEPARATE_REQUEST = re.compile(
    r"(?:[;,。!?\n]|\.\s+)\s*(?:再(?:用|给|做|帮)|另外|另有|还要|另请|然后|随后|接着|"
    r"针对(?:最佳|推荐|获选|选中)|for (?:the |our )?(?:winner|winning|chosen|selected|recommended)\b|"
    r"(?:and )?(?:then|also|afterwards|additionally|separately|independently)\b)"
)
_DETAIL = re.compile(
    r"^(?:(?:revise|update|fix) (?:the |its )?(?:instructions|examples|rules|prompt)\b"
    r"[^.!?;\n]{0,80}? (?:and |then )?)?(?:then )?(?:repeat|rerun|run) "
    r"(?:the |those )?same (?:checks|tests|cases|examples)\b|"
    r"^(?:把|将)?(?:每个|每项|各个|每一项)(?:独立)?(?:子)?任务.{0,22}(?:子代理|子智能体|subagent)|"
    r"^(?:for each|each) (?:independent )?(?:sub)?task\b.{0,35}\bsub[ -]?agent\b|"
    r"^(?:(?:it|they|the result|the output) (?:should|must|has to|needs? to|can|shall)\b|(?:同时)?还能|它(?:还|也)?(?:应|能|要|可))|"
    r"^(?:请|帮我)?(?:给|想|换|提供)(?:我)?(?:一?[个种版]|几[个种])更.{1,18}的(?:开场|开头|表述|说法|布局|排版|样式|例子|示例|设计|方案)[。.!?]?$|"
    r"^(?:重点|着重|尤其|记得|限制|前提|保留|具体|注意|要求是|要求如下|只(?:要|用|做|给|需|说|答|输出|想)|"
    r"各(?:回?答|给|限|用|写[一两三四0-9].{0,2}句)|仅(?:作|供|答|需|用|给)|"
    r"其中|比如|例如|以便|为了|不要|不用|无需|不必|原本|背景|作为|当前的|假如|如果|沿着调用链|"
    r"(?:i (?:just|only)|only|just|mostly|so that|especially|specifically|focus on|for example|include |"
    r"make sure|keep(?! this (?:utility|function|script|program|helper)\b)|avoid|"
    r"(?:make|save|deliver|package) (?:it|this|that) (?:as |in )?(?:a |one )?"
    r"(?:single[ -](?:file )?|self[ -]contained |standalone |one[ -]file )?(?:html|file)\b|"
    r"(?:check|confirm|verify|ensure) that|(?:list|group|organize) each|"
    r"the (?:title|idea|goal|background|description) is|without)\b)"
)
_PURPOSE = re.compile(r"带(?:他|她|新人|读者|学员|学生).{0,12}(?:定位|找|浏览|认识|理解|学习)|"
                      r"\b(?:for (?:an?|the|our|my) (?:usability|user|customer|design) (?:test|study|interview)|"
                      r"^(?:url|link|draft|file) for|in order to|in a (?:fresh|new) session)\b")
_FOLLOW = re.compile(r"^(?:[^\n]{1,14}(?:也要|也得|还要|也有|还缺)|(?:for|in|on) (?:a |the |our |my )?.{1,35},|"
                     r"(?:our|the|my) [a-z0-9-]+ (?:needs?|requires?|is ready))")
_NEW_SUBJECT = re.compile(
    r"^(?:[^。;!?\n]{1,28}(?:那边|这边|也请|也帮|也得|另写|请用)|再(?:改|用|去|将|把|让|写|建|加)|"
    r"另(?:外|一个|一项)|(?:the |a )?(?:other|another|second|next|separate) (?:thing|job|task|deliverable|item|project)\b|"
    r"(?:for|at|on|in) (?:the |a |our |my )?[^,;.!?]{1,36},|"
    r"(?:i|we|(?:the|our) [^,;.!?]{1,28}) (?:also |still )?(?:need|want|could (?:also )?use|require)s?\b)"
)
_ARTIFACT_REQUEST = re.compile(
    r"^(?:请|帮我|麻烦)?(?:专门|单独|独立)(?:审查|走查|评审|审阅)(?!刚|上|它|生成的)|"
    r"^(?:请|帮我|麻烦)?做一?(?:个|份|套|张)(?!更|调整|对照|比较|对比|检查|验证|测试|小结)|"
    r"^(?:请|帮我|麻烦|先|再)?(?:在|给|为|把|将|用|想|我想)?[^,。;!?]{0,32}"
    r"(?:新建|创建|开发|实现|生成|起草|编写|构建|做成)(?:一[套个封份张款])?|"
    r"^(?:please )?(?:create|build|draft|implement|write|prepare|generate|compose|design|develop)\b"
)
_PLACEMENT = re.compile(
    r"^(?:请|帮我|再)?(?:把|将)(?!它|这[个张份]|上[述面]|同一|该|刚|生成的)[^,。;!?]{2,32}"
    r"(?:嵌[到入进]|放[入进到]|移[进入到]|挂[到在]|加到|接入|装到|引入)"
)
_EXISTING = re.compile(
    r"^(?:已有|已经有|手上有|现有|之前|上次|我(?:之前|手里|手头|已|有))[^,]{0,65}(?:方案|计划|图谱|组件|文件|文档)|"
    r"^(?:(?:i|we) (?:already |just )?(?:left|saved|have|had|wrote|created|finished|completed|generated)|"
    r"[^,;]{1,75}\b(?:is|was|has been|has already been|is already) (?:ready|available|written|generated|done|complete))\b"
)
_READY = re.compile(
    r"(?:图谱|数据|文件|文档|录音|结果|表格|清单|报告|仓库)[^,;。!?]{0,12}已(?:经)?"
    r"(?:生成|整理|汇总|计算|建|准备|录制|处理|创建|完成|导出)(?:好了?|完毕|完成|过|了)?$|"
    r"\b(?:graph|data|dataset|report|file|results?|document|listing|recording) "
    r"(?:has (?:already )?been|is|was|are|have (?:already )?been) (?:already )?"
    r"(?:ready|generated|processed|prepared|recorded|built|compiled|exported|saved)$"
)
_REQUEST = re.compile(r"请|帮我|麻烦|还需|重新|再(?:来|做)|能否|怎么|\$[a-z]|\b(?:please|help|need|want|how|could|would|can)\b")
_DOMAIN = re.compile(r"(?<![a-z])(?:gpui(?:[ -]?(?:kit|component))?|pixi(?:\.?js)?|vue(?:\.js)?|react|rust|"
                     r"代码(?:知识)?图谱|code (?:knowledge )?graph)(?![a-z])")
_ELLIPSIS = re.compile(r"它的|另有|另一个|另一|也用|同一|它来|同样|其余|另外|"
                       r"\b(?:its|same|different|another|next|other|separate|also|second)\b")
_BLOCK = re.compile(
    r"\bplus (?=(?:an? (?:separate|independent)|another|also|please|write|draft|make|create|review|build)\b)|"
    r"(?:^|(?<=[,;。.!?\n]))\s*(?:另(?:一件事|一个任务|一项|外|行)|此外|还[请需]|同时(?=做|写|用|给|实现|部署|准备)|"
    r"再(?:独立|单独)|接着|另(?=把|用|调|将|给|写|做|为|请)|"
    r"(?:i|we) (?:also|separately) (?=need|want|would|have)|"
    r"第[二三四2-4](?:件事|项|个(?:问题|任务|需求))|(?:and )?(?:also|then|separately|independently|"
    r"secondly|meanwhile|while you(?:'re| are) at it|second task|next task|in addition|additionally)\b|[1-9][.)、]\s+)[,:\s]*|"
    r"\band (?:then|separately|independently|also)\b\s*|"
    r"\band (?=(?:an? (?:separate|independent)|implement|prepare|draft|design|build|develop|write|compose)\b)|[;\n]+|"
    + _NEW_TASK
)
_TRIM = " :;,。.!?\n"
_COMMAND = re.compile(
    r"(?:^|,)\s*请(?:帮我)?(?:把|将|给|为)|^要给.{0,28}(?:做个?|制作|写个?|开发|创建)|"
    r"^(?:根据|基于|结合).{0,32}(?:补写|编写|撰写|制作|生成|开发|设计|创建|起草)|"
    r"(?:^|(?<=[。;]))(?:帮忙|麻烦|帮我)?(?:新建|创建|开发|起草|编写|构建|补写|实施)|"
    r"^(?:(?:先|请|帮我|再|给|为|麻烦|现在|另|把|来|将|要).{0,12})?(?:生成|整理|起草|写|拟|审查(?!人|者|员)|部署|实现|构建|提交|创建|开发|设计)|"
    r"^(?:(?:please|now|also) )?(?:write|take|make|build|deploy|implement|draft|prepare|create|design|review)\b|"
    r"如何|怎么|怎样|(?:^|(?<=[.!?])\s+)(?:(?:can|could|would) you|how (?:do|can|should) (?:i|we))\b"
)
_STEP = re.compile(
    r"^(?:(?:最后|然后|之后|再|另|也|请|还|需要|要|同时|接着|下一步|帮我|我要|记得)[,: ]*){0,4}"
    r"[^,;。!?\n]{0,28}(?:整理成|编写|写[一份个篇]|开发|生成|审查|部署|制作|构建|创建|起草|新建|实现|导出|做一|"
    r"搭建|打开|规划|制定|核实|安排|拆成|选一|撰写|分析|评估)|"
    r"^(?:(?:and|finally|please|also|first|next|last|then|now|separately)[, ]+){0,4}"
    r"(?:draft|write|build|create|compile|implement|deploy|compose|develop|migrate|generate|"
    r"review|prepare|design|audit|produce|export|port|publish|plan|inspect|fact[ -]?check|open|"
    r"choose|lay out|compare|analy[sz]e|configure|send|summari[sz]e|set up)\b"
)
_TRIAL = re.compile(
    r"^(?:i|we) (?:also )?(?:want|need) (?:a (?:way|method|plan) to )?(?:measure|profile|time|benchmark)\b|"
    r"^(?:try|test|cap|limit|set|run|repeat|measure)\b.{0,70}\b(?:for (?:a|one|this) run\b|"
    r"(?:fps|again)\b.{0,105}\b(?:compare|measure|time|verify|check)\b)|"
    r"^(?:先|再|然后|请)?(?:限|把|改|设置).{0,28}(?:帧率|fps|[0-9]帧).{0,50}(?:比较|对比|核对|验证)"
)


@dataclass(frozen=True)
class Task:
    text: str
    family: str = ""
    implementation: str = ""


def inferred_intent(index, query, skills):
    """Auxiliary evidence for a clause lacking an explicit target or an operator cue."""
    if (not 8 <= len(query) <= 640 or not _ACTION.search(query) or _DETAIL.search(query)
            or literal(query) or text_only(query)):
        return set()
    scores = index.action_scores(query)
    if len(scores) < 2:
        return set()
    name, other = sorted(scores, key=scores.get, reverse=True)[:2]
    # The catalog and the examples must independently support a match. A
    # high score for unavailable software never promotes the next-best role.
    known = [s for s in skills if s.name != "skill-discovery"]
    if scores[name] < max(.60, minimum(name, query)) or scores[name] - scores[other] < .06:
        return set()
    target = next((s for s in known if norm(s.name) == name), None)
    if target is not None:
        support = index.similarities(known, query)
        if support[target.id] >= max(.44, max(support.values()) - .045):
            return {name}
    return set()


class _Probe:
    """A bounded memo for one split. No query, decision or permission survives the call."""
    def __init__(self, router):
        self.catalog = router.catalog
        index = getattr(router, "semantic", None)

        @lru_cache(maxsize=32)
        def probe(q):
            tokens, names = router._targets(q)
            # Auxiliary agreement can identify a boundary, but not authorize
            # a target. Return no role to the normal ranker or the host. Each
            # accepted fragment goes through full ranking and policy checks.
            if (names or not getattr(index, "action_scores", None) or not _ACTION.search(q)
                    or _DETAIL.search(q) or _PURPOSE.search(q) or _background(q)
                    or re.search(r"(?:比如|例如|其中包含|包括|\b(?:including|e\.g\.|for example) )", q)):
                return tokens, names
            vote = task_model.assess(index, q)
            if (vote and vote.score >= .4 and vote.gap >= .2
                    and vote.name not in {task_model.NATIVE, "skill-discovery"}
                    # Let shared-domain expansion supply missing framework
                    # context before a classifier-only split loses it.
                    and (not vote.name.startswith(("pixijs-", "gpui-kit")) or _DOMAIN.search(q))
                    # A family vote cannot identify a second implementation.
                    and not any(norm(group[0][0].name) == vote.name for group in
                                getattr(self.catalog, "dynamic", {}).values() if group)
                    and any(norm(s.name) == vote.name for s in self.catalog.skills)):
                scores = index.action_scores(q)
                if scores.get(vote.name, 0) >= max(.52, max(scores.values(), default=0)):
                    return tokens, {vote.name}
            return tokens, names

        self._targets = probe


def _targets(router, text):
    q = positive_request(text)
    if not q or text_only(q) or literal(q):
        return set()
    return router._targets(q)[1]


def _shared_domain(router, first, second, prior):
    """Carry over a framework for a related task, never a provider, version or prior action."""
    # A request for spacing measurements under design review does not
    # amount to a second commission to implement those widgets.
    if "gpui-kit-design-guides" in prior and re.search(
        r"间距|密度|留白|层级|边距|标注稿|\b(?:spacing|density|margins?|padding)\b", second
    ) and not re.search(r"开发|实现|代码|接入|\b(?:implement|build|code|wire)\b", second):
        return second, set()
    if "pixijs-migration-v8" in prior and re.search(r"升级|迁到|迁移|从旧版|migrat|upgrad", second):
        return second, set()
    if _TRIAL.match(second) and not _STEP.match(second):
        # A measurement of the same run doesn't inherit a framework as
        # an implicit new request for performance work.
        return second, set()
    if not _DOMAIN.search(second) and _ACTION.search(second):
        domain = _DOMAIN.search(first)
        if domain:
            expanded = domain[0] + " " + second
            extra = _targets(router, expanded)
            # The introduced subject must explain the new operation, not
            # turn an unrelated follow-up into another framework task.
            related = any(a.split("-")[0] == b.split("-")[0] for a in prior for b in extra)
            # A shared noun alone can steer a generic verb toward the nearest
            # example. Require independent lexical evidence or a reference.
            if len(extra) == 1 and not prior & extra and (
                _ELLIPSIS.search(second) or related and extra & query_parts(expanded)[1]
            ):
                return expanded, extra
    return second, set()


def _version_hits(router, family, group, text, q):
    q = variants.implementation_scope(q)
    aliases = signal_positions(q)
    matched = []
    for candidate in group:
        rule = candidate[0].variant
        hits = [norm(p) for p in rule["intents"] if p in aliases or variants.mentions(q, p)]
        if hits:
            positions = [min(aliases.get(t, len(q)), q.index(t) if t in q else len(q)) for t in hits]
            matched.append((min(positions, default=len(q)), Task(text, family,
                            router.catalog.implementation_id(candidate))))
    return sorted(matched, key=lambda x: x[0])


def _versions(router, family, group, text, q):
    return [task for _, task in _version_hits(router, family, group, text, q)]


_DISTRIBUTED = re.compile(
    r"\b(?:separately|independently|another one|a second one)\b|"
    r"分别|各[自做写来给出要建创产生成一回答说]|两[套份个边款类种项版组家端块件]|都(?:要|导入|迁|做|需要|给)|"
    r"也一样|也照做|同样(?:操作|处理|办理|迁|做|导|建)|"
    r"\b(?:both|each|two|twice|separate|respectively|likewise|as well|too)\b"
)
_OUTCOME = re.compile(r"以便|好让|这样一来|从而|\bso (?:that |the |my |our |(?:i|we|they|you) can )")
_ALL = re.compile(r"分别|各自|两[件边组套个份]|都(?:要|导入|迁|做|需要|给)|\b(?:both|each|respectively)\b")
_OPTIONAL_DETAIL = re.compile(r"(?:是否(?:需要|必须|应当|还需)|\bwhether\b)[^,;。!?\n]{0,80}$")
_RECIPIENT = re.compile(
    r"(?:^|[,。;]\s*)[给为]([^,;。!?\n]{1,16}?(?:小组|组|团队|客户|组员|同事))(?=用|在|把|将|写|起草|做|建|配|搭|实现|开)|"
    r"(?:^|[,;.] )for (?:our |the )?([a-z0-9-]{1,24} (?:team|department|group|client))\b"
)


def _operation(q):
    # Selection within a UI test is an input to an assertion. Keep any
    # separate instruction to choose between the requested deliverables.
    if "one" in q:
        q = _SELECT_INPUT.sub("input", q)
    # "Import both ... so the team can use either" describes a future
    # user choice. Count only the subjects of the requested operation.
    purpose = _OUTCOME.search(q)
    if purpose and _ALL.search(q, 0, purpose.start()) and "$" not in q[purpose.start():]:
        return q[:purpose.start()]
    return q


def _matches(router, family, group, text, q):
    q = _operation(q)
    clauses = [c.strip() for c in _SENTENCE.split(q, maxsplit=8) if c.strip()]
    new_actor = any(obligations.new_recipient(c) for c in clauses[1:])
    distributed = new_actor or _DISTRIBUTED.search(q) or len(set(_RECIPIENT.findall(q))) > 1
    if not (_PLURAL.search(q) or distributed) or _OPTION_LIST.search(q):
        return []
    if _ALTERNATIVE.search(q):
        # A local "which folder?" or "x or y?" does not make the
        # subjects of two independent questions alternatives.
        if not new_actor and ((q.count("?") < 2 and len(_SENTENCE.findall(q)) < 2) or not re.search(
            r"分别|各|两(?:边|组|套|个|份)|\b(?:two|both|each|separately|respectively)\b", q
        )):
            return []
        identified = {}
        for clause in clauses:
            versions = _versions(router, family, group, text, clause)
            if len(versions) == 1 and (_ACTION.search(clause) or re.match(r"^\s*for\b", clause)):
                identified[versions[0].implementation] = versions[0]
            elif len(versions) > 1 and alternatives(clause):
                return []
        return list(identified.values()) if len(identified) > 1 else []
    matches = _version_hits(router, family, group, text, q)
    if len(matches) < 2:
        return []
    # A conjunction joining unrelated parameters after the last product
    # ("icons and notes") is not a request to read two implementations.
    if not distributed:
        first, last = matches[0][0], matches[-1][0]
        if not _PLURAL.search(q, first, last):
            return []
        # Asking whether a second artifact is needed is not a request
        # for two versions. Preserve the ordinary single-request chooser.
        if len(matches) == 2 and _OPTIONAL_DETAIL.search(q, first, last):
            return []
    return [task for _, task in matches]


def _repeated(router, pieces):
    """Count distinct providers, not quantities in the content or repeated product names."""
    family = next(iter(pieces[0][1]))
    group = next((g for g in getattr(router.catalog, "dynamic", {}).values()
                  if norm(g[0][0].name) == family), ())
    if not group:
        return False
    distinct = set()
    for part, _ in pieces:
        versions = _versions(router, family, group, part, positive_request(part))
        if len(versions) == 1:
            distinct.add(versions[0].implementation)
    return len(distinct) > 1


def _implementations(router, text, names):
    """Explicit conjunctions can share one predicate, e.g. two hosts importing to the same app."""
    if len(names) != 1 or not getattr(router.catalog, "dynamic", None):
        return []
    family = next(iter(names))
    group = next((g for g in router.catalog.dynamic.values() if norm(g[0][0].name) == family), ())
    if not group:
        return []
    q = positive_request(norm(text))
    if _OPTION_LIST.search(_operation(q)):
        return []
    # A follow-up about "which file" or compatibility does not replace
    # explicitly enumerated targets. Keep the full prompt for page selection.
    head = _SENTENCE.split(q, maxsplit=1)
    if len(head) == 2 and head[1] and not (_MORE.search(head[1]) or _EITHER.search(head[1])):
        explicit = _matches(router, family, group, text, head[0])
        if explicit:
            return explicit
    return _matches(router, family, group, text, q)


_ORDERED = re.compile(
    r"^([^。!?;\n]{1,150})[。.!]\s*(?:请)?(?:先|首先|first\b)[,\s]*(.{3,250}?)"
    r"(?:[,。;]\s*再|(?:,\s*|\.\s+)(?:and )?then\b)\s*(.{3,250})$"
)


def _ordered(router, masked, restore):
    """An introductory project description can supply the domain of two ordered steps."""
    match = _ORDERED.fullmatch(masked)
    if not match:
        return []
    domain = _DOMAIN.search(match[1])
    if not domain or "$" in match[1]:
        return []
    tasks, families = [], set()
    for part in match.group(2, 3):
        if not _ACTION.search(part) or _DETAIL.search(part):
            return []
        text = restore(part if _DOMAIN.search(part) else domain[0] + " " + part)
        names = _targets(router, text)
        if len(names) != 1:
            return []
        tasks.append(Task(text))
        families.update(names)
    if (len(families) == 2 and len({name.split("-")[0] for name in families}) == 1
            and _targets(router, restore(match[1])) <= families):
        return tasks
    return []


def _background(text):
    """Describing completed setup does not request doing the setup again."""
    if obligations.premise(text):
        return True
    if _READY.search(text) and not _REQUEST.search(text) and not _COMMAND.search(text):
        return True
    return (_EXISTING.search(text) and not _COMMAND.search(text)
            and not re.search(r",\s*(?:run|build|create|draft|write|review|configure|check|generate|design|deploy)\b", text)
            and not re.search(r"\b(?:need|want|please|help|can|could|would|i'd like|we'd like)\b|请|帮|要|\$[a-z]", text)
            and not any(_ACTION.search(part) for part in _SENTENCE.split(text, maxsplit=5)[1:]))


def _separate(left, right, a, b):
    """An existing input is not another job. A named second result may omit its verb."""
    if _background(left) or obligations.component(right):
        return False
    # A defect in an existing program can coexist with a commission to
    # build something else. A check of a new deliverable alone is weaker.
    if b == {"debugger"} and re.search(
        r"^(?!它|这个|该|上[述面]).{1,36}(?:闪退|崩溃|卡死|报错).{0,64}(?:请|帮我|麻烦)(?:定位|排查|调试|修复)", right
    ):
        return True
    if re.search(r"知识图谱|架构图", left) and re.search(
        r"^(?:请|再)?从.{1,26}(?:系统|代码|仓库|工程).{0,24}(?:梳理|提取|抽取).{0,70}(?:做|构建|生成|给出).{0,15}流程图", right
    ):
        return True
    # A complete request to place a different object in the same
    # framework can require a narrower skill than its preceding sibling.
    if _PLACEMENT.search(right) and _SENTENCE.search(left):
        domain = _DOMAIN.search(right)
        if domain and domain[0] in left:
            return True
    if (_NEW_SUBJECT.search(right) or obligations.new_recipient(right)
            or re.search(r"[,。;]\s*(?:请|帮我|麻烦)(?:完成|制作|处理|实现|编写|开发|设计|构建|搭建)", right)
            or _EXPLICIT.search(right) or coordination.followup(right)
            or _ARTIFACT_REQUEST.search(right) and not _BACKGROUND.search(left)):
        return True
    return (len(specific(a | b)) == 2 or _COMMAND.search(left) and _COMMAND.search(right)
            or _SENTENCE.search(left) and _SENTENCE.search(right) or
            _SENTENCE.search(right) and _COMMAND.match(left)
            and not _DETAIL.search(_SENTENCE.split(right, maxsplit=1)[1].strip()))


def _commands(router, masked, restore):
    """Resolve a sequence of standalone imperatives before ranking any pair.

    "Write a Rust library. Review the Python diff." must not become a
    Rust review when it happens to follow an unrelated request. Require
    a unique local subject for every command. A bare detail or a choice
    leaves the entire sequence to normal context-aware splitting.
    """
    parts = [s.strip(_TRIM) for s in _CHAIN_CUT.split(masked, maxsplit=10) if s.strip(_TRIM)]
    if not 3 <= len(parts) <= 10:
        return []
    if any(not _STEP.match(p) or _DETAIL.search(p) or _background(p) for p in parts):
        return []
    groups = []
    for part in parts:
        text = restore(part)
        names = _targets(router, text)
        if len(names) != 1 or alternatives(part) and names != {"decision-helper"}:
            return []
        groups.append((text, names))
    if len(set().union(*(g[1] for g in groups))) != len(groups):
        return []
    return [task for text, names in groups for task in (_implementations(router, text, names) or [Task(text)])]


def _coordinated(router, masked, restore):
    """Accept just one unambiguous partition with two independent targets."""
    result = []
    for first, second in coordination.pairs(masked):
        if (alternatives(first) or alternatives(second) or _DETAIL.search(second)
                or _PURPOSE.search(second) or _background(first) or _background(second)):
            continue
        left, right = restore(first), restore(second)
        a, b = _targets(router, left), _targets(router, right)
        if len(a) == len(b) == 1 and a != b:
            if result:
                return []
            result = [task for text, names in ((left, a), (right, b))
                      for task in (_implementations(router, text, names) or [Task(text)])]
    return result


def _obligations(router, masked, restore, *, shared=False):
    """Keep each recipient's constraints with their own result, including implied verbs."""
    result = {}
    cuts = obligations.complements if shared else obligations.boundaries
    for first, second in cuts(masked):
        if (_DETAIL.search(second) or _PURPOSE.search(_SENTENCE.split(second, maxsplit=1)[0])
                or not shared and not _ACTION.search(first) or _background(first) or _background(second)
                or alternatives(first) or alternatives(second)):
            continue
        left, right = restore(first), restore(second)
        a, b = _targets(router, left), _targets(router, right)
        if not shared and len(a) == 1 and not b:
            right, b = _shared_domain(router, left, right, a)
        if len(a) != 1 or len(b) != 1 or a == b:
            continue
        # Two plausible, incompatible cuts are a reason to defer to the
        # general splitter. Never turn a hypothesis into a forced target.
        key = next(iter(a)), next(iter(b))
        result.setdefault(key, ((left, a), (right, b)))
        if len(result) > 1:
            return []
    if not result:
        return []
    return [task for text, names in next(iter(result.values()))
            for task in (_implementations(router, text, names) or [Task(text)])]


def _blocks(router, masked, restore):
    """Keep each outcome's background and constraints together before splitting small clauses.

    A product can be introduced in one sentence and the action in the next.
    Strong separators win. With punctuation alone require evidence on both
    sides and reject broader/narrower pairs. The fallback is deliberately
    bounded, and queries never enter a process-wide cache.
    """
    chain = (_commands(router, masked, restore) or _obligations(router, masked, restore)
             or _coordinated(router, masked, restore))
    if chain:
        return chain
    blocks = [restore(s.strip(_TRIM)) for s in _BLOCK.split(masked, maxsplit=10) if s.strip(_TRIM)]
    if len(blocks) >= 2:
        groups = []
        for part in blocks:
            names = _targets(router, part)
            if not names and groups:
                previous, prior = groups[-1]
                part, names = _shared_domain(router, previous, part, prior)
            if (not names or _DETAIL.search(part) or _background(part) or obligations.component(part)
                    or groups and _PURPOSE.search(_SENTENCE.split(part, maxsplit=1)[0])):
                break
            if len(names) > 1 and not alternatives(part) and _SENTENCE.search(part):
                # A connector may belong to the preceding task's instructions.
                # Try the sentence boundaries before attaching the next subject.
                break
            groups.append((part, names))
        if len(groups) == len(blocks):
            # A follow-up check of the preceding result may be surrounded
            # by unrelated tasks. Do not create a second grant or consume
            # another slot for it. Different implementations stay separate.
            folded = []
            for text, names in groups:
                if (folded and len(names) == 1 and names == folded[-1][1] and _CHECK_RESULT.match(text)
                        and not any(g and norm(g[0][0].name) in names
                                    for g in getattr(router.catalog, "dynamic", {}).values())):
                    combined = folded[-1][0] + ", " + text
                    if _targets(router, combined) == names:
                        folded[-1] = combined, names
                        continue
                folded.append((text, names))
            groups = folded
            union = set().union(*(g[1] for g in groups))
            if len(union) > 1 or _repeated(router, groups):
                return [item for text, names in groups
                        for item in (_implementations(router, text, names) or [Task(text)])]
    if len(masked) > 1400:
        return []
    cuts = [m for m in _SENTENCE.finditer(masked) if m.start() and masked[m.end():].strip(_TRIM)]
    if not 1 <= len(cuts) <= 6:
        return []
    # Keep the target of a complete opening command. A later product name
    # must not rebind it. Otherwise prefer a balanced cut to retain qualifiers.
    opening = restore(masked[:cuts[0].start()].strip(_TRIM))
    anchor = _targets(router, opening) if len(cuts) > 1 and _COMMAND.match(opening) else set()
    for cut in sorted(cuts, key=lambda m: abs(len(masked) - 2*m.start())):
        left = restore(masked[:cut.start()].strip(_TRIM))
        right = restore(masked[cut.end():].strip(_TRIM))
        if (not left or _DETAIL.search(right) or _PURPOSE.search(_SENTENCE.split(right, maxsplit=1)[0]) or
                re.match(r"^(?:它有|文中有|据说|(?:it|the document) (?:contains|includes|mentions)\b)", right) or
                not (_ACTION.search(left) and _ACTION.search(right))):
            continue
        a, b = _targets(router, left), _targets(router, right)
        if len(anchor) == 1 and a != anchor:
            continue
        if len(a) == 1 and not b:
            right, b = _shared_domain(router, left, right, a)
        if len(a) == 1 and a == b and not alternatives(masked) and _repeated(
            router, [(left, a), (right, b)]
        ):
            return [Task(left), Task(right)]
        if len(a) == len(b) == 1 and a != b and _separate(left, right, a, b):
            return [Task(left), Task(right)]
    return []


def split(router, query):
    """Split only when each fragment has separate evidence. Preserve weak modifiers with their subject."""
    q = norm(query)
    if "\u0001" in q or "\u0002" in q:
        return [Task(query)]
    masked, restore = mask(q)
    masked = scope(masked)
    q = restore(masked)
    focused = positive_request(q)
    if not focused or literal(focused):
        return [Task(query)]
    if not (_PLURAL.search(q) or _DISTRIBUTED.search(q) or _BOUNDARY.search(q)):
        return [Task(query)]
    options = _OPTION_LIST.search(_operation(masked)) and not _SEPARATE_REQUEST.search(masked)
    if options and not re.search(
        r"加权|决策矩阵|评估标准|\b(?:weighted|weights?|criteria|decision matrix|trade[ -]?offs?)\b", masked
    ):
        return [Task(query)]
    router = _Probe(router)
    blocks = _ordered(router, masked, restore) or _blocks(router, masked, restore)
    if options:
        # Choosing a supplier is itself a deliverable. Without an independently
        # identified decision request, keep alternatives within a single menu.
        if not blocks or not any(_targets(router, part.text) == {"decision-helper"} for part in blocks):
            return [Task(query)]
    if blocks:
        return blocks
    if not options and not alternatives(masked):
        pair = _obligations(router, masked, restore, shared=True)
        if pair:
            return pair
    if masked.count("?") > 1 or _DISTRIBUTED.search(masked) and alternatives(masked):
        questions = _implementations(router, q, _targets(router, q))
        if questions:
            return questions
    if alternatives(_operation(masked)) and not _EXPLICIT.search(masked):
        return [Task(query)]
    raw = _BOUNDARY.split(masked, maxsplit=10)
    segments = [restore(s.strip(" :;,。.\n")) for s in raw if s.strip(" :;,。.\n")]
    if len(segments) <= 1:
        if not getattr(router.catalog, "dynamic", None):
            return [Task(query)]
        return _implementations(router, q, _targets(router, q)) or [Task(query)]
    separate_questions = masked.count("?") >= 2
    pieces = []
    leading = []
    for segment in segments:
        if pieces and (_DETAIL.search(segment) or _PURPOSE.search(segment) or obligations.component(segment)):
            pieces[-1][0] += ", " + segment
            continue
        if not pieces and _background(segment):
            leading.append(segment)
            continue
        names = _targets(router, segment)
        if not names and leading and not pieces:
            # A shared introduction may supply a framework for both items.
            # It must not manufacture a goal from an earlier background statement.
            domain = _DOMAIN.search(" ".join(leading))
            if domain and not _DOMAIN.search(segment) and _ACTION.search(segment):
                names = _targets(router, domain[0] + " " + segment)
        if not names and pieces:
            segment, names = _shared_domain(router, pieces[-1][0], segment, pieces[-1][1])
        if names and (not pieces or _ACTION.search(segment) or _EXPLICIT.search(q)
                      or separate_questions and not re.match(r"正文|内容|说明|其中|标题", segment)
                      or any("-" in name and name in segment for name in names)):
            if pieces and _BACKGROUND.search(segment) and not _ACTION.search(segment):
                pieces[-1][0] += ", " + segment
            else:
                pieces.append([", ".join([*leading, segment]), names])
                leading.clear()
        elif pieces:
            pieces[-1][0] += ", " + segment
        else:
            leading.append(segment)
    if len(pieces) < 2:
        return _implementations(router, q, _targets(router, q)) or [Task(query)]
    # Repeated clauses refining the same goal must not create extra groups,
    # unless they require different registered versions.
    combined = []
    for part, targets in pieces:
        if combined and targets == combined[-1][1] and len(targets) == 1 and not _repeated(
                router, [combined[-1], (part, targets)]):
            combined[-1][0] += ", " + part
        else:
            combined.append([part, targets])
    pieces = combined
    # The intersection is usually one target with several constraints. Keep
    # repeated outcomes together unless different approved versions were named.
    if len({name for _, targets in pieces for name in targets}) == 1:
        found = _implementations(router, q, pieces[0][1])
        if found:
            return found
        if not _repeated(router, pieces):
            return [Task(query)]
    if not _EXPLICIT.search(q):
        joint = _targets(router, q)
        union = {name for _, targets in pieces for name in targets}
        if len(pieces) == 2 and pieces[1][1] < pieces[0][1] and joint == pieces[0][1]:
            return [Task(query)]
        if len(joint) == 1 and (all(joint <= names for _, names in pieces)
                               or joint == specific(union) and not _FOLLOW.search(pieces[-1][0])):
            return [Task(query)]
        if len(joint) == 1 and len(union) > 1:
            # A new subject and its own action outrank a whole-query
            # specialization rule, unless this is a detail of one workflow.
            if (len(specific(union)) == 1 or not any(
                _FOLLOW.search(part) or _ACTION.search(part) and _ACTION.search(pieces[0][0])
                for part, _ in pieces[1:]
            )):
                return [Task(query)]
    tasks = []
    for part, targets in pieces:
        tasks.extend(_implementations(router, part, targets) or [Task(part)])
    return tasks
