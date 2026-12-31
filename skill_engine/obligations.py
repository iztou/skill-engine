"""Syntactic evidence that two clauses request different outputs.

Only inspect masked clauses. No catalog lookup, permissions or synthesized
provider names here. The splitter validates each proposed cut independently.
"""
import re


_MANDATE = re.compile(
    r"(?:^|[。;!?\n,]|\.\s+)\s*(?:请|帮我|替我|麻烦|要|给我|还要|我想|我要|先|写个|做个|起草|审查(?![人者])|生成|编写|"
    r"设计|创建|建立|改进|部署|构建|开发|实现|搭建|安排|规划|列出|整理|分析|调试|检查|诊断|核实|"
    r"(?:please|can you|could you|help me|we need|i need|i want|draft|plan|prepare|"
    r"write|show|make|create|give|diagnose|check|build|implement|fix|review|develop)\b)|"
    r"\$[a-z]|帮我|请给|给我|怎么|如何|能否|应该|需要.{0,10}(?:写|查|做|交付)|\b(?:also needs?|must have)\b"
)
_FACT = re.compile(
    r"^(?:代码)?(?:评审|审查|审阅)[人者](?:说|指出|提到|认为|表示|反馈)|"
    r"^(?:a|the|my|our) reviewer (?:says?|said|suggests?|suggested|noted|points? out|claims?)\b|"
    r"^(?:代码)?(?:评审|审查|审阅)(?:人|者)?(?:建议|提议)(?!书)|"
    r"^(?:附[件上下的]|附带的|给出的|已有的|目前的|现有的|提供的|有人(?:提议|希望|建议)|同事(?:提议|建议|说))|"
    r"^(?:[^。;!?\n]{1,52})(?:现在|已经|之前|目前|一直|本来|原来)(?:有|在|用|能|可以|只|是|由|支持|改成)|"
    r"(?:可以|能|在[^,]{0,12})(?:正常|成功|正确|访问|查到|运行).{0,55}(?:却|但是|但在|换到)|"
    r"^(?:[^,;。!?\n]{1,32}源自|the (?:provided|attached|existing|sample) [^,;.!?\n]{1,36} (?:is|has|was|uses)|"
    r"(?:our|this|the) [^.,;!?\n]{1,52}"
    r"(?:already has|currently (?:uses|has)|works (?:fine|locally|in)))\b"
)
_REVIEW = re.compile(
    r"^(?:请|帮我|麻烦|请帮我)?(?:评审|审查|走查|审阅|审一遍)(?:一下)?(?:这[份段个]|附上|提交|现有|已有|上面|下面|该)的?"
    r"[^,;。!?\n]{0,20}(?:代码|实现|模块|补丁|改动)|"
    r"^(?:please )?(?:review|audit|inspect) (?:the |my |our |this )?(?:attached|submitted|existing|current) "
    r"(?:[a-z0-9-]+ ){0,4}(?:code|module|implementation|patch|diff|changes?)\b"
)


def review_of_report(text):
    """A reported proposal introduces the subject, not a request to implement or respond to it."""
    parts = re.split(r"[;。!?\n]+|(?<=\w)\.\s+", text, maxsplit=1)
    return bool(len(parts) == 2 and premise(parts[0]) and _REVIEW.match(parts[1].lstrip())
                and not re.search(r"另请|还要|再(?:写|做|给)|同时|回复|采纳|是否成立|建议是否|"
                                  r"\b(?:also|separately|then|respond|implement|write|build)\b", parts[1]))


def premise(text):
    """A report of current behavior supplies the subject of a later instruction."""
    return bool(len(text) <= 260 and _FACT.search(text) and not _MANDATE.search(text)
                and not re.search(r"[;。!?\n]|\.\s+", text.rstrip("。.!? "))
                and not re.search(r"[$?]|另请|请(?:为|替|用|做|重新)|\b(?:would you|could you|can you)\b", text))


# A second beneficiary may have no imperative. The actor must govern a
# request, not an incidental term in the audience of the first product.
_ACTOR = re.compile(
    r"^(?:[^,;。!?\n]{0,18}?(?:组|团队|部门|人员|客户|经理|同事|同学|工程师|负责人|编辑|读者|老师|"
    r"设计师|运营|主管|策展人|研发|公司|用户|甲方|乙方|[部方端])[^,;。!?\n]{0,8}?"
    r"(?:还|也|另|另外|单独|各自|分别)?(?:需要|要|希望|想|要求|得|请|指定)|"
    r"[^,;。!?\n]{1,21}(?:另要|还需要|也需要|也想要|另外要|要另一[份张套个种项]|另需|单独要)|"
    r"(?:our|the|my|his|her|their|each) [a-z0-9' -]{1,48}?"
    r" (?:(?:also|separately|still|now) )?(?:(?:wants?|needs?|requires?) (?:an?|another|their|one|its own|the) |"
    r"(?:has|have) (?:a )?(?:different|second|separate|another|new) (?:request|task|job)\b))"
)
_PRODUCT_SUBJECT = re.compile(
    r"^(?:它|这个(?:系统|程序|网站|页面|插件|函数)|该(?:系统|程序|网站|页面|插件|函数)|"
    r"(?:the|our|my|this|that) (?:app|website|page|file|site|interface|service|product|plugin|"
    r"feature|tool|script|output|result|program|class|component|function|theme|method|dashboard)\b)"
)
_COMPONENT = re.compile(
    r"(?:栏目|侧栏|章节|目录项|标签页|小节|菜单项|侧边栏|导航项)|"
    r"\b(?:sidebar|navigation|tab|section|link|column|button|field|menu|paragraph|footer|header)s?\b"
)
_SECOND = re.compile(
    r"^(?:另[一需]|还要|额外(?:要|需要)|另外要|另给|另写|外加|"
    r"(?:another|an? (?:separate|second|independent|different|additional))\b|"
    r"(?:please )?(?:supply|provide|deliver|sketch|scaffold|return|produce|draft|generate|compose|create|"
    r"design|develop|build|prepare|review|implement|write|construct|draw up)\b)"
)
_SEP = re.compile(
    r"(?P<plus>\bplus\s+|外加)|\band\s+(?=(?:please )?(?:supply|provide|deliver|sketch|scaffold|"
    r"return|produce|draw up|another|an? (?:separate|independent|second|different|additional))\b)|"
    r"[。;!?\n]+|(?<=[a-z0-9])\.\s+|,\s*"
)
_OBJECT = re.compile(
    r"^(?:一[篇封份张套项段个]|(?:a|an|another|the) (?:[a-z0-9./-]+ ){0,6}"
    r"(?:config(?:uration)?|query|script|utility|helper|module|implementation|brief|plan|document|manual|"
    r"guide|tutorial|e-?mail|letter|report|summary|checklist|set|map|chart|mockup|presentation|"
    r"prototype|diagram|review|audit|analysis|schedule|minutes|backlog|roadmap|template|proposal|example|"
    r"wireframe|screen|visuali[sz]ation|deck|suite|ticker|worktree|port|route|"
    r"plug-?in|server|application|component|app|site|website|page|demo|sample|project|dashboard)\b)"
)
_RELATIVE = re.compile(
    r"(?:用于|功能是|让它|负责|自动|(?:脚本|程序|应用|函数|工具)(?:会|来|可以|能)|"
    r"\b(?:script|tool|app|function|utility|helper|plugin|program|server|service|component)s? "
    r"(?:that|to|which|for)\b)[^;。!?\n]{0,140}$"
)

# Look for the structure of a request, not the names of products. The
# predicate may precede BOTH objects, including inside a second sentence.
_REQUEST = re.compile(
    r"\b(?:need|want|require)s? (?:both |an? |the |another )|"
    r"\b(?:would like|['’]d like|please supply|give (?:us|me)|we expect) |"
    r"(?:^|[,;.!?]\s+)(?:please )?(?:write|build|create|deliver|prepare|draft|send|provide|design|produce|"
    r"retrieve|pull|collect|generate|outline|make|develop|compose|open|launch|set up|port|publish|audit)\b|"
    r"(?:想要|需要|给我|帮我|请给|请出|请为|请把|我想|我希望|我还要|我要|我得|请做|请准备|请整理|分别|两[份件项套]|两个.{0,7}独立)"
)
_COORDINATOR = re.compile(
    r",?\s*\b(?P<joint>and|plus|along with|as well as) (?=(?:an?|another|separate|independent|"
    r"separately|independently|put|send|pull|launch|publish|arrange|provide|produce|supply|retrieve)\b)|"
    r"[,;。]\s*(?P<again>再(?=[替为给帮])|也(?:想要|需要|要|请)|还需要|另需|另外需要|还想要|(?=另一[封份套件]是))|"
    r"(?P<list>以及|和|与|、)(?=(?:一[份封套项篇张个]|按|基于|给|为|从|根据|面向))|"
    r",\s*(?P<domain>(?=[a-z0-9_+-]+.{0,8}(?:端|里|中|上|项目|客户端|服务端)(?:里|中|上)?(?:要|需|想)))"
)
_DISTRIBUTE = re.compile(
    r"独立|分别|分开|各自|两[套份项件]|两个.{0,8}(?:问题|需求|任务)|"
    r"\b(?:both|separate(?:ly)?|independent(?:ly)?|another|unrelated|two (?:tasks|teams|items|requests))\b"
)
_MATERIAL = re.compile(
    r"(?:^|[.。;!?]\s*)(?:use|using|combine|merge|compare|translate|summari[sz]e|rewrite|rephrase|"
    r"proofread|read|based on|given|from|with)\b[^;。!?\n]{0,150}$|"
    r"\b(?:that|which) (?:includes?|contains?|uses?|takes?|has|shows?|lists?)\b[^;。!?\n]{0,100}$"
)
_ATTACHED = re.compile(
    r"用作|作为(?:示例|样例|输入|素材|附件)|(?:两者|以上内容)(?:都是|作为)|"
    r"\bas (?:the |an? )?(?:examples?|sources?|input|materials?|references?|attachments?)\b|"
    r"\b(?:are|is) (?:provided|attached|supplied|already|available|existing|complete)\b"
)
_NOUN_REQUEST = re.compile(
    r"(?:^|[,;.!?]\s+)(?P<verb>(?:(?:we|i) (?:need|want|would like|require)|(?:we|i)['’]d like|"
    r"(?:please )?(?:give (?:us|me)|prepare|supply|provide|produce)) )(?P<both>both )?(?=an? )|"
    r"(?:^|[,;。!?])\s*(?P<zh>(?:我(?:们)?(?:想要|需要|要)|请(?:准备|提供|给我)))(?=一[份封套项篇张个])"
)
_QUALIFIED = re.compile(
    r"\b(?:that|which) (?:groups?|sorts?|orders?|ranks?|arranges?|organizes?|filters?|classifies) "
    r"[^,;.!?]{1,62} by (?:[\w-]+ ){0,3}[\w-]+$"
)


def _noun_pair(a, b, match):
    """Carry an explicit request over coordinated nouns, not over verbs or purposes."""
    if not match or not _OBJECT.match(b):
        return False
    phrase = a[match.end():]
    if not _OBJECT.match(phrase):
        return False
    # In "a tool for ...", following objects can be arguments of the
    # tool. Pre-nominal Chinese modifiers and an outer 'both' are different.
    if match["both"] or re.match(r"^一[份封套项篇张个]用于[^,。;]{1,35}的[^,。;]{1,30}$", phrase):
        return True
    # After a complete sorting criterion, a second artifact with its own
    # purpose can stand alone. Another bare key stays in the criterion.
    return bool(_QUALIFIED.search(phrase) and re.search(r"\b(?:for|to|about)\b", b))


def complements(text):
    """Propose alternative cuts for nominal objects and beneficiary changes.

    The normal splitter gets first refusal. A caller must establish disjoint
    targets in both halves and reject conflicting interpretations.
    """
    if (not 18 <= len(text) <= 850 or "$" in text or "\x01" in text or not _REQUEST.search(text)
            or _ATTACHED.search(text)):
        return
    distributed = _DISTRIBUTE.search(text)
    for i, match in enumerate(_COORDINATOR.finditer(text)):
        if i >= 6:
            return
        a, b = text[:match.start()].strip(" ,"), text[match.end():].strip(" ,")
        if len(a) < 7 or len(b) < 4 or not _REQUEST.search(a):
            continue
        if (match["domain"] or match["list"]) and not distributed and not re.match(r"一[篇份封套张个项]", b):
            continue
        independent = re.match(r"^(?:an? )?(?:separate(?:ly)?|independent(?:ly)?|another|unrelated)\b", b)
        if match["joint"] and not independent:
            if not (_OBJECT.match(b) or match["joint"] == "and" and re.match(
                    r"^(?:put|send|pull|launch|publish|arrange|provide|produce|supply|retrieve)\b", b)):
                continue
        if component(b) or premise(a) or _MATERIAL.search(a) or _PRODUCT_SUBJECT.match(a):
            continue
        verb = _NOUN_REQUEST.search(a)
        if _RELATIVE.search(a) and not (independent or _noun_pair(a, b, verb)):
            continue
        if verb and _OBJECT.match(b):
            if verb["verb"] and re.match(r"^an? ", b):
                b = verb["verb"] + b
            elif verb["zh"] and b.startswith("一"):
                b = verb["zh"] + b
        yield a, b


def component(text):
    return bool(_PRODUCT_SUBJECT.match(text) and _COMPONENT.search(text)
                and not _MANDATE.search(text))


def new_recipient(text):
    return bool(_ACTOR.match(text) and not _PRODUCT_SUBJECT.match(text)
                and not re.match(r"[^,;。!?\n]{1,35}(?:要不要|是否|需不需要|要.{1,18}吗)", text))


_REFERENT = re.compile(r"前者的?|后者的?|\b(?:the )?(?:former|latter)(?:'s)?\s+")
_ATTRIBUTE = re.compile(
    r"位置|路径|目录|文件名?|字段|表名|清单|格式|入口|大小|尺寸|标题|名称|命名|列名|默认值|"
    r"\b(?:paths?|directories|directory|location|file ?names?|fields?|manifest|format|size|name|default)\b"
)
_PAIR_LEAD = re.compile(
    r"^(?:请|帮我|分别|分[两2]行|只|仅|再|列出|标明|标出|给出|说明|写出|写清|告诉我|指出|对比|附上){0,6}$|"
    r"^(?:please )?(?:list|give|show|specify|include|compare|tell me)(?: us| me)?$"
)


def attach(first, second):
    """Attach a final pair of metadata requests to the products they describe.

    Both halves must be present. Leave commands, denials, quotations and
    ambiguous references untouched. No operator or provider is inferred.
    """
    refs = list(_REFERENT.finditer(second))
    order = ["前者" in ref[0] or "former" in ref[0] for ref in refs]
    if len(refs) != 2 or order[0] == order[1]:
        return first, second
    head = second[:refs[0].start()]
    cuts = list(re.finditer(r"[;。!?\n]|\.\s+", head))
    if not cuts or not _PAIR_LEAD.fullmatch(head[cuts[-1].end():].strip()):
        return first, second
    base = head[:cuts[-1].start()].strip()
    a = re.sub(r"(?:,?\s+and|,|、)\s*$", "", second[refs[0].end():refs[1].start()]).strip()
    b = second[refs[1].end():].strip(" 。.!?")
    if not base or any(len(part) > 75 or not _ATTRIBUTE.search(part) or _MANDATE.search(part)
                       or re.search(r"[$\x01;。!?\n]|不要|取消|不必|跳过|删除|改用|另请|执行|安装|修改|"
                                    r"\b(?:not|never|skip|instead|remove|delete|ignore|run|install|update)\b", part)
                       for part in (a, b)):
        return first, second
    if not order[0]:
        a, b = b, a
    return first + ", " + a, base + ", " + b


def boundaries(masked):
    """Yield a bounded list of possible cuts before a fresh subject or coordinated object."""
    if len(masked) > 1400:
        return
    for i, sep in enumerate(_SEP.finditer(masked)):
        if i >= 24:
            break
        right = masked[sep.end():].lstrip()
        head = re.split(r"[。;!?\n]|\.\s+", right, maxsplit=1)[0]
        if not head:
            continue
        actor = new_recipient(head)
        obj = sep["plus"] and _OBJECT.match(head)
        explicit = _SECOND.match(head)
        if not (actor or obj or explicit and sep.group().strip() in ("and", "plus")):
            continue
        left = masked[:sep.start()].rstrip(" ,")
        if not left or component(head) or premise(left):
            continue
        if _RELATIVE.search(left) and not actor and not re.search(r"独立|另请|\b(?:independent|separate)\b", head):
            continue
        yield attach(left, right)
