"""Recognise coordinated complements on masked text, without granting access.

Return candidate boundaries, never skill names. The splitter must still
establish both targets independently. No ambient subject is copied into a
second task unless it was the actual shared predicate.
"""
import re


_PAIR = re.compile(
    r"^(?:(?:we|i|the team) (?:need|want|would like)|(?:please )?(?:deliver|prepare|write|draft|create|give (?:us|me))) "
    r"(?:both\b|two (?:[a-z-]{2,18} )?(?:pieces|items|things|outputs|deliverables|documents|requests|tasks|assets|jobs|versions)\b)|"
    r"^(?:请|帮我|给我|我|我们|需要|要|准备|想要|写|做|给|麻烦){1,6}(?:两[份件个项种套]|以下两|分别)"
)
_JOIN = re.compile(r"\b(?:and|plus) |以及|和|与|、")
_ANOTHER = re.compile(
    r"^(?:after (?:that|this|it is (?:done|ready))|afterwards|next|following that|once (?:done|complete))[ ,]+"
    r"(?:please )?(?:review|audit|inspect|evaluate|assess)\b.{0,130}\b(?:list|report|findings|recommendations|memo)\b|"
    r"^(?:之后|接下来|最后|然后|再|完成后)[, ]*(?:请|帮忙)?(?:审查|审核|走查|评估).{0,60}(?:清单|报告|列表|结论)"
)
_PREREQUISITE = re.compile(
    r"^(?P<main>[^。;!?\n]{5,230}?)(?:,? (?:once|after|when) you(?:['’]ve| have)? |"
    r",\s*(?:前提是|之前请|先请你|在此之前请?))"
    r"(?P<source>[^。;!?\n]{5,200}?)(?:[;。!?\n]+|\.\s+|,\s*)"
    r"(?P<request>(?:i|we) (?:also |still )?(?:want|need|would like) (?:the |your |that )?"
    r"(?:analysis|report|summary|notes|research|chart|results|diagram|plan|findings|table|list|documentation|guide)"
    r"(?: as well| too| separately| as a separate (?:deliverable|file|item))?|"
    r"(?:分析|审查|统计|报告|图表|对比表|清单|结果|数据|纪要|汇总|方案|计划|文档)(?:结果|报告|本身)?"
    r"也(?:得|要|请)(?:单独)?(?:给我|交付|提交|附上|发我)?)[。.! ]*$"
)
_SOURCE_ACTION = re.compile(
    r"^(?:used?|run|ran|conduct(?:ed)?|analy[sz]ed?|generated?|prepared?|draft(?:ed)?|"
    r"computed?|build|built|created?|check(?:ed)?|compared?|research(?:ed)?|review(?:ed)?|write|written)\b|"
    r"^(?:用|做|汇总|分析|写|编写|调研|绘制|制作|核查|审查|整理|把|将)"
)
_EXISTING = re.compile(
    r"现成|已有|现有|附件|所附|已给出|提供的|昨天|"
    r"\b(?:existing|provided|supplied|attached|previous|original|previously|already|yesterday)\b"
)
_PARTICIPLE = {"written": "write", "built": "build", "reviewed": "review", "ran": "run",
               "used": "use", "prepared": "prepare", "created": "create", "checked": "check",
               "compared": "compare", "drafted": "draft", "generated": "generate"}
_EXTRA = re.compile(r"另[外写做]|再[做写]|还要|\b(?:and then|separately|in addition|another task)\b")
_MATERIAL = (
    r"(?:(?:参考|基于|利用|根据|按照|结合|参照|用)(?:已有|现成|已给出|现有|所附|提供)的?|"
    r"(?:using|based on|from|according to|with reference to) (?:the |our |my |your )?"
    r"(?:existing|provided|supplied|attached|previous|original) )"
    r"(?P<input>[^,。;.!?\n]{2,128})"
)
_GOAL = r"(?P<goal>[^;。.!?\n]{4,260})"
_BEFORE = re.compile(
    r"(?:再|然后|接着)?" + _MATERIAL +
    r"(?:,\s*|(?=制定|撰写|编写|制作|起草|绘制|生成|创建|设计|实现|规划|开发))" + _GOAL
)
_AFTER = re.compile(_GOAL + r"(?:,\s*| +)" + _MATERIAL)
_DOCUMENT = re.compile(
    r"纪要|文档|意见|结果|资料|表格|分析|报告|矩阵|手册|数据|汇总|清单|图表|"
    r"\b(?:notes|minutes|documentation|reference|review|findings|results|report|analysis|matrix|data|summary|table|list)\b"
)
_OUTPUT = re.compile(
    r"(?:写|绘制|起草|制作|编写|生成|创建|实现|设计|制定|规划|开发|整理出|画|补齐|补全).{0,55}"
    r"(?:邮件|信函|文档|指南|报告|计划|脚本|程序|函数|插件|网页|网站|图表|柱状图|折线图|条形图|散点图|热力图)|"
    r"\b(?:draft|write|create|implement|generate|design|build|prepare|draw|develop|compose|make)\b.{0,90}"
    r"\b(?:e-?mail|letter|documentation|reference|guide|report|plan|script|program|function|plugin|website|chart|graph)\b"
)
_ADDITIONAL = re.compile(
    r"另|还要|再(?:做|写|起草|给|用|制定)|也(?:要|给|请)|并(?:且|做|写|提交|导出)|"
    r"\b(?:then|also|plus|too|and (?:the |a )?(?:separate|draft|create|write|generate|design|send|produce|make|give|"
    r"check|review|edit|update|implement|build|draw|plan|document|audit|inspect|prepare|fix|test))\b"
)
_CHANGE_INPUT = re.compile(
    r"^(?:请|帮我)?(?:把它|将它|将其|把其中|修改|修正|改正|编辑|审查|校对|评估|调整|检查|核对|润色)|"
    r"^(?:please )?(?:change|modify|fix|update|edit|review|check|verify|revise|proofread|correct|audit|inspect)\b"
)
_FINISHED_INPUT = re.compile(
    r"^(?P<material>(?:[^;。.!?\n]{0,80}已(?:经)?(?:用[^,;。.!?\n]{1,18})?"
    r"(?:完成|整理|分析|生成|汇总|计算|制作|准备|导出|做完|写|处理|录制)[^;。.!?\n]{0,35}|"
    r"(?:we|i|our team)(?:'ve| have)? (?:already |just )(?:run|performed|completed|compiled|analy[sz]ed|written|"
    r"created|prepared|calculated|finished|exported|reviewed|generated)\b[^;.!?\n]{1,125}))"
    r"(?:[;。!?\n]+|\.\s+)\s*(?P<goal>.+)$"
)
_INSTRUCTION = re.compile(
    r"请|帮我|核对|核实|校验|验证|检查|确认|如果|假如|是否|怎么|如何|再(?:写|做|查|给)|"
    r"^(?:先|再|把|将|用|根据|基于|按照|分析|统计|汇总|处理|绘制|撰写|审查|整理)|"
    r"已(?:经)?(?:整理|汇总|计算|提交|生成|准备|处理|录制|分析|导出|完成)(?:好|过|完)?的|"
    r"\b(?:please|help|check|verify|could|would|should|if|whether|before|then|now|need|want)\b"
)
_RESULT = re.compile(r"代码审查|代码评审|分析|任务清单|sql|\b(?:revenue|statistics|metrics|totals)\b")
_OWN_PLAN = re.compile(
    r"^(?:before (?:i|we|our team) (?:start |begin )?(?:write|writing|draft|drafting|design|designing|create|build|"
    r"make|implement|develop|send|publish|submit|review|prepare|run|deploy)\b[^,;.!?\n]{2,92}|"
    r"在?(?:我|我们|我们团队)(?:自己|开始|动手)?(?:写|制作|提交|实现|设计|开发|做|部署|发布|发给|整理|起草)"
    r"[^,;。!?\n]{1,55}之前),\s*(?:你(?:只需要|只用|只需)?|(?:you )?(?:only need to |just ))?"
    r"(?P<task>.+)$"
)
_ANAPHORA = re.compile(
    r"^(?P<action>(?:再|并|请|帮我){0,3}(?:把|将))(?:这份|上述|前述|这次|刚才的|上一步的)"
    r"(?:统计|汇总|分析|计算|查询)(?:结果|数据)(?=画成|绘制成|制成|写成|转成|做成)"
)


def without_material(masked):
    """Set aside a supplied document only for an explicit new deliverable.

    Never discard a named tool, further instruction, or the subject of an
    operation like 'review the existing code'. The caller keeps the full
    original request for the host.
    """
    if len(masked) > 420 or "$" in masked or "\u0001" in masked:
        return masked
    # The user's future action motivates the request. It is not delegated.
    personal = _OWN_PLAN.match(masked)
    if personal:
        return personal["task"]
    # Retain the output verb, but don't let a reference to an earlier
    # result cast a second policy vote for the operation that produced it.
    masked = _ANAPHORA.sub(r"\g<action>结果", masked)
    text = masked.strip().rstrip("。.")
    # A statement of completed work may use exactly the same verbs as
    # a requested prerequisite. Drop it only for a *new*, self-contained
    # deliverable. "Check the results" still needs the input's subject.
    completed = _FINISHED_INPUT.match(text)
    if completed:
        material, goal = completed["material"], completed["goal"]
        if ((_DOCUMENT.search(material) or _RESULT.search(material))
                and not _INSTRUCTION.search(material) and not _ADDITIONAL.search(material)
                and _OUTPUT.search(goal) and not _CHANGE_INPUT.match(goal)):
            return goal
    if not _EXISTING.search(text):
        return masked
    match = _BEFORE.fullmatch(text) or _AFTER.fullmatch(text)
    if (match and _OUTPUT.search(match["goal"]) and _DOCUMENT.search(match["input"])
            and not _CHANGE_INPUT.search(match["goal"]) and not _ADDITIONAL.search(text)):
        return match["goal"].strip()
    return masked


def followup(right):
    """Auditing an output can itself have a separately requested deliverable."""
    return bool(_ANOTHER.search(right))


_REQUIRES = re.compile(
    r"^(?P<goal>[^。;!?\n]{5,200}?)"
    r"(?:\.\s+to [^,;.!?\n]{2,60} first,\s*|[。;](?:为了|为此)[^,;。!?\n]{0,40},?请?先)"
    r"(?P<input>[^。;!?\n]{3,180})"
    r"(?:\band (?:also )?(?:deliver|give|provide|send|share)\b.{0,55}\bseparately|"
    r"[, ]?(?:并|也)(?:把.{1,25})?单独(?:交付|提交|提供|给我).{0,25})[。.! ]*$"
)
_BEFORE_BOTH = re.compile(
    r"^(?:before (?:you )?(?P<en>(?:draft|write|prepare|draw|create|build|design|generate|compose|"
    r"drafting|writing|preparing|drawing|creating|building|designing|generating|composing) [^,;.!?\n]{2,120})|"
    r"(?:在|你|请|帮我){0,3}(?P<zh>(?:给|为|把|将|起草|绘制|制作|创建|编写|写|设计|生成|画)[^,;。!?\n]{2,72})之前)"
    r",\s*(?:请?先|(?:please |first ){1,2})?(?P<first>[^;。!?\n]{3,190}?)(?:[。;!?,]|\.\s+)\s*"
    r"(?:(?:(?:i|we) (?:need|want)|deliver|send|return|provide|give (?:us|me)) both\b.{0,24}|"
    r"两[项份个样件者]都(?:要|给我|交付|提供)|(?:把|将)?[^,。;!?]{1,12}也(?:交付|给我|发我|要|提交))[。.! ]*$"
)
_GERUND = {"drafting": "draft", "writing": "write", "preparing": "prepare", "drawing": "draw",
           "creating": "create", "building": "build", "designing": "design", "generating": "generate",
           "composing": "compose"}
_REQUEST_PAIR = re.compile(
    r"^(?:(?:we|i) (?:need|want|would like)|(?:please )?(?:give (?:us|me)|prepare|deliver))\b|"
    r"^(?:请|麻烦|我|我们|想|还|给我){0,4}(?:需要|想要|要|请给我)"
)
_RESULT_PAIR = re.compile(
    r"(?:\b(?:and|plus) (?=(?:an?|another) )|(?:和|及|以及|与)(?=一[份封张篇个项套]))"
)
_DERIVED_CUT = re.compile(
    r"\b(?:and|then) (?=(?:use|using|from|based on) (?:this|those|the|these|its|that|your) "
    r"(?:output|results?|findings|report|data|notes|decisions|analysis|guide|plan|feedback)\b)|"
    r",\s*(?=(?:再|然后|接着)(?:根据|按照|基于|据此|利用)|"
    r"(?:将|把)(?:其中|第[一二三四五六七八九十0-9]+[期轮步阶段]|前[一两]期).{0,10}(?:再|进一步|拆成|排成))"
)
_ARTIFACT = re.compile(
    r"文档|纪要|审查|代码改动|图表|项目计划|清单|指南|报告|方案|统计|分析|邮件|里程碑|"
    r"\b(?:minutes|notes|review|report|plan|roadmap|milestones?|analysis|sql|chart|guide|documentation|email|results?)\b"
)
_SECOND = re.compile(
    r"邮件|报告|方案|文档|清单|指南|迭代|图表|[状线点力]图|"
    r"\b(?:e-?mail|chart|plot|graph|sprint|backlog|guide|reference|analysis|report|plan|presentation|proposal)\b"
)


def _outcomes(text):
    """Only explicit deliverables qualify, never two features of a program."""
    cuts = _RESULT_PAIR if _REQUEST_PAIR.match(text) else _DERIVED_CUT
    for cut in cuts.finditer(text):
        left, right = text[:cut.start()].strip(" ,:"), text[cut.end():].strip(" ,:。!?.")
        if (_ARTIFACT.search(left) and _SECOND.search(right)
                and not re.search(r"脚本|程序|工具|插件|\b(?:scripts?|programs?|tools?|plugins?)\b", left)
                and not _CHANGE_INPUT.match(right)):
            yield left, right


def pairs(masked):
    """Yield ordered (prerequisite, main) or coordinated noun phrases."""
    if not 12 <= len(masked) <= 700 or "$" in masked:
        return
    before = _BEFORE_BOTH.fullmatch(masked)
    if before and not _EXISTING.search(before["first"]):
        result = before["zh"] or before["en"]
        head, space, tail = result.partition(" ")
        yield before["first"].strip(), _GERUND.get(head, head) + space + tail
        return
    match = _REQUIRES.fullmatch(masked)
    if match and _SOURCE_ACTION.match(match["input"]) and not _EXISTING.search(match["input"]):
        yield match["input"].strip(), match["goal"].strip()
        return
    match = _PREREQUISITE.fullmatch(masked)
    if match and _SOURCE_ACTION.match(match["source"]) and not _EXISTING.search(match["source"]):
        # The perfect tense here describes requested future work. Normalize
        # the local command only, never a statement that a past review exists.
        head, space, tail = match["source"].strip().partition(" ")
        yield _PARTICIPLE.get(head, head) + space + tail, match["main"].strip()
        return
    start = _PAIR.match(masked)
    if not start:
        yield from _outcomes(masked)
        return
    if _EXTRA.search(masked) or re.search(r"[;。!?\n]\s*\S|\.\s+\S", masked):
        return
    # A conjunction may join fields within one artifact. The caller checks
    # both sides and abstains if several different partitions are possible.
    cuts = list(_JOIN.finditer(masked, start.end()))
    if len(cuts) > 4:
        return
    for cut in cuts:
        left = masked[:cut.start()].strip(" ,:")
        right = masked[cut.end():].strip(" ,:。!?.")
        if left and right:
            yield left, right
