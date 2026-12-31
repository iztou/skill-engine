"""Scope the work requested by a clause, before retrieval and policy checks.

A request can describe a result, the material to use, and a way to check
the result. Only the result should compete for a skill. All functions here
operate on masked, normalized text. No input is saved or sent to a model.
"""
import re


# The splitter and dependency tests must agree on what counts as an action.
ACTION = re.compile(
    r"(?:要|请|把|给|将|用|做|写|起草|审查|整理|生成|部署|移植|制作|创建|看|搭建|配置|"
    r"评审|开发|设计|分析|实现|检查|规划|制定|排[一出好下]|导入|迁移|处理|梳理|构建|核实|求证|查|对比|修|搭|拟|新建|另建|打包|提取|"
    r"改|加|调|换成|替换为|求|缺|想|帮|还剩|启动|查看|怎样|能否|也得|应该|如何|怎么|哪[里个一]|还差|准备|产出|得做|"
    r"审一下|审一审|查一查|找找|看看|麻烦|让|另有|也要|拆成|统计|汇总|加权|列出|画|补上|包成|润色|校对|搭个|驱动|"
    r"读透|带我|讲讲|讲清|理清|打开|截图|截张|访问|操作|导出|解读|查询|核对|解释|编辑|审一|迁|安排|绑定|选择|权衡|选一|\$[a-z])|"
    r"\b(?:use|please|run|set|write|draft|build|review|audit|read|ask|create|send|inspect|"
    r"make|deploy|plan|generate|migrate|configure|summari[sz]e|prepare|port|analy[sz]e|check|"
    r"test(?= (?:its?|the|this|our|my|your|an?|each|these|both)\b)|"
    r"design|compose|convert|implement|fix|move|transfer|import|start|organize|develop|export|"
    r"needs?|wants?|(?:would|'d) (?:also )?like|put|give|research|deliver|schedule|show|take|go live|capture|help|"
    r"could|can|should|what|where|how|wire|troubleshoot|add|compare|translate|publish|mock|which|"
    r"trace|explain|map|extract|refactor|improve|restore|replace|profile|recommend|animate|play|turn|"
    r"query|verify|scaffold|fetch|pull|draw|render|lay out|sketch|pick|present|transform|propose|"
    r"bring|package|launch|initiali[sz]e|arrange|calculate|choose|rework|redesign|keep|prevent|"
    r"exclude|restrict|remove|stop|simulate|enable|disable|automate|track|preload|score|look up|find|group|"
    r"assess|rebuild|weight|collect|cite|loop|pause|filter|screenshot|handle|assemble|investigate|bundle|go through|rank|cut|"
    r"supply|provide|compile|rerun|reduce|split|bend|tune|connect|optimi[sz]e|establish|define|leave|a separate|an independent|"
    r"document|edit|proofread|weigh|debug|speed up|draw up|refresh|apply|select|diagnose|work through|walk me|deliverables?|"
    r"(?:another|a second|the other|the next) (?:project|item|job|thing|task|request))\b"
)

# A heading, location, or arithmetic exercise can mention even the exact name
# of a technical product. Require a closed question and no commission to act.
_LOGISTICS = re.compile(
    r"教室|课表|培训班|讲座|[班课]在|上.{0,12}课|工位|座位|楼层|会场|房间|展位|"
    r"\b(?:class(?:es)?|course|workshop|seminar|lecture|room|hallway|classroom|booth|seats?)\b"
)
_LOCATION = re.compile(
    r"(?:去|到|走|在)哪(?:边|里|儿|[一几]?[栋层间号个])|哪[条个](?:路|方向|教室|房间)|几点|第几排|几楼|"
    r"\b(?:which (?:way|room|floor|classroom|hall|seat|table|door|building|direction)|"
    r"where (?:do|should|must|will|would) (?:i|we|they) (?:go|walk|meet|sit|head|turn|line up)|"
    r"(?:turn|go) (?:left|right)|"
    r"what (?:time|room|day|floor)|when (?:does|do|is|was) (?:the|my|our))\b"
)
_QUANTITY = re.compile(
    r"\d+|[一两二三四五六七八九十百千万半]+|"
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
    r"twenty|thirty|fifty|hundred|twice|double|half|dozen|each|every)\b"
)
_COUNT = re.compile(
    r"(?:增加?|减少?|扩大|缩小|增大|变成|翻|[乘除]以?).{0,10}(?:倍|半|成|%).{0,6}(?:多少|几)|"
    r"一共|总共|合计|共有|还剩|总数|相差|找(?:零|回|给|还)(?:多少|几)|(?:付|花|剩|差)多少钱|"
    r"[有用剩了是需]?几[位个次张行篇条件节组份排本秒页人封名天只轮幅门场小时]|"
    r"\b(?:how (?:many|much|long)|what (?:is|would be|was) the (?:total|number|sum|difference)|"
    r"which (?:has|had|is) (?:more|fewer|larger|longer)|what(?:'s| is) left)\b"
)
_GIVEN = re.compile(
    r"只凭|仅凭|仅根据|光凭|单凭|从这.{0,10}(?:看出|判断|推断)|按.{0,12}的说法|能(?:否|不能)推断|"
    r"\b(?:from (?:that|this|these|the text) alone|can (?:one|we|you) (?:infer|conclude) from|"
    r"what (?:can|could) (?:one|we|you) infer|does (?:this|that) imply)\b|"
    r"(?:凡是|所有|每[个位家]).{1,160}(?:能否|可以|一定|能不能)(?:推出|得出|断定|确定|说明)|"
    r"\b(?:all|every(?:one|body)?|anyone|anybody|no one|nobody)\b.{1,280}"
    r"\b(?:can (?:we|i|you|one) (?:infer|conclude|deduce|tell)|does it follow|must (?:we|they|he|she|it))\b"
)
_PAPER = re.compile(r"双面|两面打印|\b(?:double[ -]sided|duplex|on both sides)\b")
_LAST_PAGE = re.compile(
    r"(?:最后|末[页张]|背面|反面).{0,30}(?:背面|反面|空白|有字|空着|印字)|"
    r"\b(?:back|last|final|reverse|other side)\b.{0,60}\b(?:blank|print(?:ed)?|empty|text|ink|writing)\b"
)
_SOCIAL = re.compile(
    r"陪我(?:吐槽|聊聊|聊两句|说说话)|(?:讲|说)[一两]个笑话|(?:接个|玩个)梗|"
    r"\b(?:tell me a joke|let me vent|cheer me up|(?:think of|suggest|come up with) "
    r"(?:another|a|a new|a better|a funny|a silly) (?:pun|joke|nickname|name in the same (?:spirit|vein)))\b"
)
_RECALL = re.compile(
    r"记忆窍门|记忆口诀|助记法|怎么记住这两个词|"
    r"\b(?:memory (?:trick|aid)|mnemonic(?: device)?|trick (?:to|for) remember(?:ing)?)\b"
)
_REQUESTED = re.compile(
    r"\$[a-z]|写(?:一|个|成|出|封|份|好|代码|脚本|函数)|起草|编写|程序|搭建|开发|实现|配置|优化|安装|运行|"
    r"排查|修复|设计|创建|构建|审查|评审|改造|整理|生成|绘制|绘图|重画|重绘|重做|续做|可视化选|制作|核实|调研|导入|"
    r"逐行|接入|部署|推荐|评估|给出.{0,8}(?:建议|方案|实现)|查阅|请(?:用|把|比较|帮)|帮我|帮忙|"
    r"\b(?:write|implement|build|draft|design|generate|prepare|debug|inspect|review|audit|"
    r"deploy|implementing|configure|install|summari[sz]e|optimi[sz]e|migrate|recommend|edit|"
    r"develop|create|research|fact[ -]?check|troubleshoot|teach|validate|set up|set the|"
    r"should (?:we|i) use|how (?:do|can) (?:we|i) (?:make|use|add|change|set|apply|test)|"
    r"sql|pandas|dataframe|query|schema)\b"
)
_CONSTRAINT = re.compile(
    r"最多|最少|限制|上限|下限|建议|允许|规范|属性|参数|怎么|如何|报错|示例|实现|"
    r"\b(?:allowed|required|permitted|maximum|minimum|limit|must|recommended|example|"
    r"property|option|parameter|method|default|compatible|documentation|best practice)\b"
)
_QUESTION = re.compile(
    r"你觉得|想问|能不能|有没有|第几|什么|哪个|哪种|能否|[吗呢]|"
    r"\b(?:who|why|what|which|how|can|could|does|would|will|where|when|should)\b"
)
_COMMISSION = re.compile(
    r"请|帮忙|要做|做[一个份]|开始|模拟一|安排|指导|带我|给我|教我|怎么|如何|怎样|"
    r"\b(?:use|start|run|do a|take|let's|need|want|please|help|prepare|teach|show me|interview me|"
    r"conduct|simulate|practice|role[ -]?play|ask me|how (?:do|can|should|would) (?:i|we|you))\b"
)


def incidental_question(text):
    """A native classifier may decline a weak topic, never an explicit instruction."""
    return bool(_QUESTION.search(text) and not (
        _REQUESTED.search(text) or _CONSTRAINT.search(text) or _COMMISSION.search(text)
    ))


def self_contained(text):
    """Detect the requested operation, independently of course and product names."""
    if not 8 <= len(text) <= 640 or _REQUESTED.search(text):
        return False
    if _LOGISTICS.search(text) and _LOCATION.search(text):
        return True
    if _CONSTRAINT.search(text):
        return False
    if _RECALL.search(text) and re.search(
        r"单词|词汇|区别|拼写|混淆|\b(?:mix(?:ing)? up|confus\w*|spell\w*|words?|difference|tell .{1,32} apart)\b",
        text,
    ):
        return True
    if _SOCIAL.search(text) and not _COMMISSION.search(text):
        return True
    if _GIVEN.search(text) and "?" in text:
        return True
    # A quantity in a statement ("几条记录", "how many ... to fetch") is
    # not a question. Look for the unknown in the final clause.
    question = re.split(r"[,。;!\n]|\.\s+", text.rstrip("。!."))[-1]
    if ("?" in question and not _COMMISSION.search(text)
            and re.search(r"提[到及]了?几[样件种个]|列出(了)?几[种个]|"
                          r"\bhow many (?:different )?(?:items|things|objects|names|tools|products)"
                          r" (?:are|were) (?:listed|mentioned|named)\b", question)):
        return True
    if ("?" in question and _PAPER.search(text) and _LAST_PAGE.search(question)
            and _QUANTITY.search(text) and re.search(r"页|\bpages?\b", text)):
        return True
    return bool(_COUNT.search(question) and ("?" in question or re.search(r"(?:总共|一共|合计|共有|还剩).{0,8}几", question))
                and len(_QUANTITY.findall(text)) >= 2)


# Clauses with a fresh recipient, independent result or explicit skill name
# may refer to an earlier item without being subordinate to it.
_FRESH = re.compile(
    r"环境变量|令牌|凭据|\b(?:environment variables?|tokens?|credentials?)\b|"
    r"\$[a-z]|单独|另(?:外|行|一件|一项|一个|做|写|给)|独立(?:的|地|完成|做)|"
    r"\b(?:separately|independently|unrelated|another|a separate|a different|second (?:task|deliverable))\b"
)
_SOURCE = re.compile(
    r"^(?:请|先|再|并|然后|并且|还要|也|帮我){0,3}"
    r"(?:[找查核列引附给对比翻搜回标用]|调研|需要|根据|搜集|收集|提供|交叉|每.{0,6}结论|结论).{0,39}"
    r"(?:来源|原文|原始|证据|出处|史料|依据|一手|权威|引文|参考资料)|"
    r"^(?:(?:and|then|first|also|please|do|you can) )*"
    r"(?:find|research|i need|we need|check|show|quote|support|cite|include|attach|provide|gather|collect|use|look up|back up|"
    r"cross[ -]?check|corroborate|identify|consult|give|search)\b.{0,64}"
    r"\b(?:sources?|evidence|references?|citations?|records?|quotes?|links?|originals?|primary data)\b"
)
_CLAIM = re.compile(
    r"事实核查|核实|查证|求证|核查|辟谣|说法|属实|可信度|文献综述|论文分析|"
    r"\b(?:fact[ -]?check|claim|rumou?r|debunk|verify|true|is it (?:accurate|correct)|"
    r"literature review|substantiate|accurate)\b"
)
_SOURCE_RESULT = re.compile(
    r"报告|综述|邮件|调研(?:报告|项目)|文档|可视化|图表|"
    r"\b(?:report|survey|literature review|article|email|presentation|chart|comparative study)\b"
)
_CLAIM_CHECK = re.compile(
    r"^(?:再|也|请|帮我|还要|然后){0,3}(?:核实|核查|查证|求证|检查).{0,14}(?:说法|传[言闻]|消息|是否属实)|"
    r"^(?:(?:and|then|please|also) )*(?:fact[ -]?check\b|(?:check|verify|investigate)\b.{0,24}"
    r"\b(?:claims?|rumou?rs?|statement|assertion)\b)"
)
_THIRD_PARTY_CLAIM = re.compile(
    r"(?:声称|宣称|自称|断言|据说|有人说)|"
    r"\b(?:claims?|claimed|asserts?|asserted|states?|alleges?|alleged)\b"
)
_CHECK_REFERENCE = re.compile(
    r"^(?:请|再|也|然后){0,3}(?:核实|求证|查证|验证).{0,12}(?:这[一条个句]|此[事言]|上述)|"
    r"^(?:(?:also|please|then) )*(?:check|verify|fact[ -]?check|corroborate) "
    r"(?:that|this|it|the assertion|the statement)\b"
)
# A reviewer brief and the collection of feedback are steps within a
# review request. Assessing, acting on, or replying to comments is a new job.
_COMMISSION_REVIEW = re.compile(
    r"(?:发起|安排|请求|邀请|找人).{0,18}(?:审查|审阅|评审)|"
    r"\b(?:request|commission|arrange|ask for|schedule|seek) .{0,30}\breview\b"
)
_REVIEW_LOGISTICS = re.compile(
    r"^(?:再|最后|并|然后|接着|请|帮我)*(?:(?:准备|整理|附上|列出|写清|说明|给出)"
    r".{0,40}(?:提交范围|起止提交|基线提交|评审人|审查人|审阅人|评审重点|检查范围)|"
    r"(?:把)?(?:收集|汇集|征集|等待|拿到|等到)?(?:审查|评审)?(?:反馈|意见)(?:收回|汇总|收集|拿回)?)|"
    r"^(?:(?:then|also|please|finally) )*(?:(?:provide|include|prepare|list|attach) "
    r".{0,36}(?:commit range|base and head|review brief|reviewer's checklist)|"
    r"(?:collect|gather|wait for|solicit) (?:the |their |reviewers?'? )*(?:feedback|comments))\b"
)
_REVIEW_RESPONSE = re.compile(
    r"收到|已有|现有|合理|成立|处理|回复|答复|逐条|采纳|落实|反驳|驳回|回应|"
    r"\b(?:received|existing|assess|reply|evaluate|respond|address|apply|implement|reject|triage)\b"
)
_USE_EVIDENCE = re.compile(
    r"^(?:再|请|然后|并|接着){0,3}(?:(?:用|拿|根据|基于|结合|借助|利用)(?:它们?|[这那]些(?:资料|来源|证据|材料|记录)?|"
    r"上述(?:资料|结果|证据|材料|来源))来?|以此|据此)|"
    r"^(?:(?:and|then|please|also) )*(?:use|using|with|from) (?:it|them|that|these|those|the)"
    r"(?: (?:materials?|sources?|records?|findings?|evidence|references?))? (?:to )?"
)
_TOOL_TEST = re.compile(
    r"^(?:(?:and|then|also|please) )*use .{0,36}\b(?:test utils|testing library) to (?:mount|render|exercise)\b|"
    r"^(?:再|另|请|然后|也|并|接着){0,3}(?:用|使用|借助).{1,30}(?:验证|测试|检查)(?!结果|输出|是否|刚|生成|它|这个|同一)"
    r".{0,26}(?:接口|组件|程序|函数|服务|单元测试|api|模块|应用)|"
    r"^(?:(?:and|then|also|please) )*(?:use|run) .{1,38} to (?:test|check|verify|validate) "
    r"(?!(?:your|it|the same|the new|this|that|the resulting)\b).{0,42}"
    r"\b(?:api|component|application|service|function|implementation|module|endpoint|tests?)\b"
)
# The input is already owned by the user, or named as the means for checking
# the result. A new operation *on* that input still needs its own evidence.
_INPUT = re.compile(
    r"^(?:(?:再|并|请|接着|然后|也|最后|还要|先|之后)){0,3}(?:"
    r"(?:拿|取|借用|沿用|参照|照|对照|翻|从|用|使用|借助|复查|开着|对着|回到|检查|用到).{0,60}"
    r"(?:核[实对查]|检查|复查|验证|确认|对比|来判断|来显示|试[一用跑]|跑一|校对|确保|复核|当作|当[作做]|试一下)|"
    r"(?:(?:.{0,12})?(?:沿用|照着|借用|复用))(?:原有|现成|已有|现有|附件|.{1,20}里)|"
    r"(?:每[个条项]|把谈到的|其中的|各项).{0,22}(?:结论|里程碑|决定|数据|论点|观点).{0,20}(?:核实|排好|排序|出处|核对))|"
    r"^(?:(?:and|then|also|please|now|finally|afterwards) )*(?:"
    r"(?:use|take|compare|check|test|try|trace|verify|run|exercise|validate|match|check out|review|cross[ -]?check|"
    r"double[ -]?check|check over|test against|look at)\b.{0,95}"
    r"\b(?:against|to (?:make sure|ensure|test|verify|check|confirm|see (?:if|whether)|illustrate|compare)|"
    r"as (?:your |a |the )?(?:sample|fixture|reference|input|baseline|test case)|for (?:verification|comparison)|"
    r"with (?:the |our )?(?:supplied|attached|provided|existing|original))\b|"
    r"(?:use|keep) .{1,36} from .{1,40}\b(?:guide|attachment|manual|notes|transcript|specification)\b|"
    r"reconcile (?:these|the|those|its) .{1,35} with\b|"
    r"(?:try|exercise|run|test) (?:both |the |each |these |our |this |your ).{0,65}"
    r"\b(?:outputs?|examples?|existing|supplied|attached|provided|resulting|just built)\b|"
    r"(?:trace|tie|link|map) (?:each|every) (?:finding|comment|suggestion|conclusion)|"
    r"(?:before|after) you (?:show|send|deliver|hand|share)|"
    r"(?:reproduce|retest|retry) (?:it|this|that|the (?:issue|crash|failure|problem))\b)"
)
_NEW_RESULT = re.compile(
    r"开发|部署|另写|起草|实现|制作|导出(?!的)|搭建|新建|创建|迁移|重构|"
    r"\b(?:build(?! to\b)|implement|create|draft|deploy|write|port to|migrate|redesign|design|generate|produce|"
    r"deliver|publish|export|configure|install|set up)\b"
)
_PRESENTATION = re.compile(
    r"^(?:请|最后|只|就|再|用|给我|要|我只要){0,5}(?:一|两|三|几|[1-5])(?:句|行|段|点).{0,9}"
    r"(?:建议|(?:评审|审查|修改)意见|答复|回答|说明|理由|结论|小结|总结|解释|说清|讲清)|"
    r"^(?:回复|回答|答复|输出|答案|结果|结论|说明)(?:请|要|控制|保持|需要|尽量|务必|写|用|按|可以|采用).{0,18}"
    r"(?:格式|简短|简洁|扼要|语气|字以内|[句段行]即可)|"
    r"^(?:请|就|直接|只需|再)?(?:按|以|用).{0,16}(?:的)?(?:格式|口吻|语气|风格)(?:来)?(?:回复|回答|输出|答复|给出|写.{0,6}[句行段])|"
    r"^(?:please )?(?:keep|limit|restrict|format|express|present) (?:the|your|this) "
    r"(?:answer|response|reply|output|explanation|result)\b|"
    r"^(?:use |in )?(?:the )?(?:style|format|tone|voice) of .{0,46}(?:for (?:the|your) (?:answer|reply|response)|$)|"
    r"^(?:please )?(?:just )?(?:answer|reply|explain|give (?:me|us)) (?:it |that |this )?"
    r"(?:in |with |using |a )?(?:one|two|a single|a few|three)[ -](?:short )?(?:lines?|sentences?|paragraphs?|bullets?)\b"
)
_DERIVED = re.compile(
    r"^(?:这样|以便|从而|为此|保证|确保|方便|使得|好让|免得|否则|如果|如有|发现.{0,8}就|有偏差|有误|遇到|"
    r"当.{0,20}时(?:应|不应)|回到.{0,12}时检查)|"
    r"^(?:(?:and|then|also) )?(?:so (?:that|i|we|it|the)|if (?:it|they|there|you)|"
    r"to (?:avoid|ensure|confirm|prevent|verify|make sure)|make sure|ensure|checking (?:each|the|every))\b"
)
_ACCEPTANCE = re.compile(
    r"^(?:请|然后|最后|再|并){0,3}(?:确认|检查|核实|验证)(?:一下)?(?:刚才|上述|这些|它|当前|该|这个|这段|能否)|"
    r"^(?:(?:then|also|and|finally|please) )*(?:proofread|edit|check|refine) "
    r"(?:the|this|your|that) (?:reply|email|letter|message|draft|output|result|response)\b"
)
_WRITING = re.compile(r"\b(?:write|draft|reply|compose|prepare|send|rewrite)\b|撰写|起草|写|整理|生成")

# A revision has a direct object. Nouns *after* "against" or "using" are
# references for the check. Don't promote them into additional deliverables.
_REVISION = re.compile(
    r"^(?:请|也|再|然后|最后|并|顺便){0,4}(?:校对|复核|润色|编辑|检查|审查|审阅|验证|调整|调试|测试)|"
    r"^(?:(?:and|then|also|please|finally) )*(?:check|proofread|edit|review|fix|test|validate|verify|revise|inspect)\b"
)
_REFERENCE = re.compile(r"\b(?:against|with|using|for|to ensure|according to)\b|是否|有无|有没有|能否")
_EXTERNAL = re.compile(
    r"收到|原有|同事的|别人|寄来|附件[附中里]|原来的|昨天|上周|别人发的|"
    r"\b(?:attached|received|incoming|sent|earlier|previous|yesterday|someone else|existing|last week|from my)\b"
)
_OBJECTS = (
    re.compile(r"邮件|信件|回信|信函|邀请函|函件|\b(?:e-?mails?|letters?|messages?|reply|response)\b"),
    re.compile(r"代码|补丁|变更|提交|\b(?:code|pull request|patch|diff|pr|commit|changeset)\b"),
    re.compile(r"文章|文稿|稿件|文档|手册|\b(?:article|manuscript|manual|documentation|user guide)\b"),
    re.compile(r"网页|网站|界面|\b(?:website|web page|landing page|web app|homepage)\b"),
)


def different_object(prior, part):
    """A check of an unrelated artifact or external copy is a separate request."""
    # A demonstrative may refer to a new assertion after the commission.
    # Resolve it before either acceptance checks or source checks are removed.
    if _CHECK_REFERENCE.match(part) and _THIRD_PARTY_CLAIM.search(_JOIN.split(prior)[-1].strip()):
        return True
    # "against" can introduce a diagnostic baseline, not just acceptance
    # criteria for the preceding task. Require an explicit diagnostic object.
    if re.match(r"^(?:(?:and|then|also|please) )*(?:check|trace|compare|match) "
                r"(?:the |our |this )?(?:stack (?:dumps?|traces?)|tracebacks?|crash logs?)\b", part):
        return True
    if _TOOL_TEST.match(part) and not re.search(
        r"刚才|刚刚|上述|这个结果|\b(?:just (?:built|wrote|created|generated)|from the previous step)\b", part
    ):
        return True
    action = _REVISION.search(part)
    if not action:
        return False
    subject = _REFERENCE.split(part[action.end():action.end()+75], maxsplit=1)[0]
    if re.match(r"\s*(?:it\b|them\b|your (?:work|draft)|它|刚才|刚刚|生成的)", subject):
        return False
    for pattern in _OBJECTS:
        if pattern.search(subject):
            return bool(_EXTERNAL.search(subject) or not pattern.search(prior))
    return False


_GIVEN_DATA = re.compile(
    r"^(?:手上|手头|我(?:想把|有)|把|给|用)?(?:这[份张]|现成的?|已有的?|已经|已汇总).{1,34}"
    r"(?:表格?|统计结果|汇总|画成图|绘成图)(?:,对比[^,]{1,24})?,"
    r"(?=(?:请|帮我)?(?:选|挑|推荐|用|哪).{0,10}(?:图表|种图|张图|个图))"
)
_JOIN = re.compile(
    r"[;。!?\n]+|(?<=\w)\.\s+|,\s*|"
    r"\band (?=(?:then |also )?(?:use|check|try|compare|test|review|find|gather|give|draft|design|write|"
    r"build|create|implement|deploy|run|verify|generate|set up|prepare|compile|inspect|make|analy[sz]e)\b)"
)
_TOPIC_START = re.compile(
    r"^(?:另外|此外|另有|第二[项件个]|我们?(?:打算|正准备|手里有)|"
    r"(?:also|separately|independently|secondly|(?:i|we) (?:have|plan|need|want|"
    r"(?:wrote|built|created|received|prepared) (?:an?|another|a new|my|our)))\b)"
)


def _fronted_evidence(text, cuts):
    """Resolve 'find sources, use those to verify X' before discarding inputs."""
    for i, separator in reversed(list(enumerate(cuts))):
        start = cuts[i-1].end() if i else 0
        source = text[start:separator.start()].strip()
        if ("\u0001" in source or not _SOURCE.match(source)
                or _SOURCE_RESULT.search(source) or _FRESH.search(source)):
            continue
        tail = text[separator.end():].lstrip()
        use = _USE_EVIDENCE.match(tail)
        # Without a reference, require a bare sourcing instruction. "Find
        # sources for my report" has its own object and stays separate.
        if not use and (not _SOURCE.fullmatch(source) or re.search(
                r"关于|针对|有关|(?:给|为).{1,16}找|\b(?:about|on|for|concerning)\b", source)):
            continue
        goal = tail[use.end():] if use else tail
        if _CLAIM_CHECK.match(goal) and not _FRESH.search(_JOIN.split(goal, maxsplit=1)[0]):
            text = text[:start] + goal
    return text


def primary(text):
    """Retain actionable clauses. Explicit references and genuine new work take priority."""
    # Aggregate values already supplied as input are not a request for a
    # data analysis. Retain any operation actually requested on the data.
    given = _GIVEN_DATA.match(text)
    if given and not re.search(r"[。?!;$]|请|分析|计算|统计一下|查询|sql", given[0]):
        text = text[given.end():]
    if len(text) > 2400 or not ACTION.search(text):
        return text
    cuts = list(_JOIN.finditer(text))
    if not 1 <= len(cuts) <= 32:
        return text
    if _CLAIM.search(text):
        reduced = _fronted_evidence(text, cuts)
        if reduced != text:
            text = reduced
            cuts = list(_JOIN.finditer(text))
    removed = []
    # A second task may need a framework mentioned in its own opening
    # clause. Don't let a verb in the first task turn that into a reference.
    start = 0
    for i, sep in enumerate(cuts):
        stop = cuts[i + 1].start() if i + 1 < len(cuts) else len(text)
        part = text[sep.end():stop].strip()
        if _TOPIC_START.match(part):
            start = sep.end()
        if ";" in sep[0] or "\n" in sep[0]:
            start = sep.end()
        if not part or _FRESH.search(part) or "\u0001" in part:
            continue
        prior = text[max(start, sep.start()-360):sep.start()]
        if (_REVIEW_LOGISTICS.match(part) and _COMMISSION_REVIEW.search(prior)
                and not _REVIEW_RESPONSE.search(part) and not _NEW_RESULT.search(part)):
            removed.append((sep.start(), stop))
            continue
        # The reviewer's suggestion is an input to be assessed. Removing
        # that assessment would leave the proposed change as a command.
        if re.search(r"(?:评审|审查|审阅)(?:人|者)?的?(?:意见|建议|反馈)", prior) and re.search(
                r"(?:核实|核对|验证).{0,12}(?:意见|建议|反馈|是否成立|是否合理)|该不该采纳", part):
            continue
        presentation = _PRESENTATION.search(part)
        if (not (ACTION.search(prior) or presentation and re.search(r"原型|网页|页面|界面", prior))
                or different_object(prior, part) or _CLAIM_CHECK.search(part)):
            continue
        support = (_SOURCE.search(part) and _CLAIM.search(prior) and not _SOURCE_RESULT.search(part))
        followup = (removed and removed[-1][1] == sep.start() and re.match(r"^(?:再|并)?(?:检查|确认|验证)", part))
        revision = _ACCEPTANCE.search(part) and _WRITING.search(prior)
        if not _NEW_RESULT.search(part) and (support or presentation or
                _INPUT.search(part) or _DERIVED.search(part) or followup or revision):
            removed.append((sep.start(), stop))
    for start, end in reversed(removed):
        text = text[:start] + text[end:]
    return text
