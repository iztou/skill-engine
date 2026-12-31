"""Separate what the user wants delivered from how to check or name that result.

These predicates see normalized text with quoted arguments masked. Apply them
only to retrieval. Never rewrite the task passed to the host or grant a read.
"""
import re

from .relations import different_object

# Keep a new imperative even after a dependent check ("test it and write
# a release note"). A comma by itself is not a new deliverable.
_STEP = re.compile(
    r"[;。!?\n]+|(?<=\w)\.\s+|,\s*|"
    r"\band (?=(?:then |also )?(?:test|run|try|check|validate|verify|inspect|"
    r"prepare|draft|design|build|create|write|compose|make|deploy|review|audit|implement|analy[sz]e)\b)|"
    r"(?=并(?:用|在|验证|测试|确认|试跑|再|给|生成|写|检查|部署|开发|实现|制作))"
)
_CREATE = re.compile(
    r"写个|"
    r"开发|实现|创建|构建|搭建|搭个|新建|部署|编写|生成|产出|制作|设计|写成|做成|打包|起草|配置|移植|写一|做一|添[加上]|加[上一个]|"
    r"\b(?:develop|implement|create|build|make|generate|draft|compose|design|configure|write|"
    r"package|set up|deploy|prepare|scaffold|construct|convert|port)\b"
)
_DEPENDENT = re.compile(
    r"^(?:再|并|然后|请)?(?:审一遍|检查|复查|测试|审查)(?:刚|这次|刚刚)?(?:移植|改写|重构|转换|生成)后(?:的|是否)|"
    r"^(?:it|they|this|these|the (?:result|output|implementation|code|script|program|app|tool|function|plugin)) "
    r"(?:should|must|needs? to|has to|is supposed to|will|can|shall)\b|"
    r"^(?:它们?|该(?:应用|程序|插件|工具|组件|函数|脚本)|生成的(?:代码|内容|结果))"
    r"(?:应该|必须|需要|得|应当|应能|可以|要能|会)|"
    r"^(?:(?:and |also )?(?:then |finally |please )?)"
    r"(?:run|try|validate|verify|test|exercise|check|debug|refine|revise|improve|adjust|tweak|proofread|edit|fix|inspect|retest) "
    r"(?:it|this|that|them|the result|the output|your (?:work|draft|implementation|solution|output))"
    r"(?: (?:out )?(?:against|on|in|with|using|for|before|once|under|if|and|to|by|again|locally|as|from|"
    r"meets?|works?|passes?|can|does|still)\b|\s*[.:]?\s*$)|"
    r"^(?:请|再|然后|接着|之后|并|最后|做完后|写好后|完成后|顺便){0,3}(?:"
    r"(?:对|用|拿|将|把)?(?:它|它们|成品|产物|该插件|这个脚本|这个技能|生成的结果).{0,20}(?:测试|试跑|验证|检查|跑[一下遍]|试用)|"
    r"(?:拿|用|在).{1,24}(?:样[本例]|示例|案例|数据|文件|日志|记录|报错|输入|环境).{0,6}(?:试跑|试用|验证|测试|跑一|调试)|"
    r"(?:试跑|试用|验证|测试|检查)(?:一[下次])?(?:它|该插件|这个脚本|这个技能|成品|产物|生成的结果)|"
    r"(?:调试|验证|测试|检查|核实|修订|复查|校对|润色)(?:一[下次])?(?:刚.{0,8}的|(?:这|该)(?:个|条|一|份|封|次|步|段|项))|"
    r"(?:润色|校对|试跑|测试)一下$|(?:在浏览器[中里]?)?打开刚.{0,10}(?:链接|地址|网址|页面)|"
    r"(?:根据|按)(?:试跑|验证|测试|运行|执行|反馈)?结果.{0,6}(?:调整|修改|改进|完善|修正))"
)
_REVIEW = re.compile(r"(?:代码|专项|改动|仓库|模块).{0,12}(?:审查|走查|评审)|(?:审查|走查|评审).{0,36}(?:代码|模块|改动)|"
                     r"\b(?:code review|review|audit|inspect)\b.{0,40}\b(?:code|patch|changes?|commit|pull request)\b")
_REVIEW_DETAIL = re.compile(
    r"^(?:看|留意|关注|重点查|检查).{0,24}(?:是否|有没有|错误处理|错误传播|内存|资源释放|并发问题|异常处理)|"
    r"^(?:look (?:for|at)|check|focus on) (?:the )?(?:resource|error|race|memory|concurrency|performance)\b|"
    r"^(?:and )?(?:cite|include|list|identify|point to|quote) (?:the )?(?:relevant |specific |exact |affected )?"
    r"(?:lines?|files?|line numbers?|code locations?)\b"
)
_FINISHED = re.compile(
    r"^(?:再|等|待|请|然后|最后)?(?:做|写|打包|构建|生成|开发|部署|实现|提交|安装|导入|启动|接入|迁移|交付)"
    r"(?:好[了后]?|完[了后]?|完成后|之后|后)(?:再|请|要|得)?"
)
_VERIFY = re.compile(
    r"验证|看看|确认|检查|核对|试[验跑用]|验一[下遍]|查一[下查]|能否|是否|能不能|有没有|点[击几一两三]"
)
_INTERACTION = re.compile(
    r"^(?:please )?(?:let|allow|enable|have) (?:the |our |a )?"
    r"(?:users?|customers?|children|kids?|visitors?|readers?|players?|students?) (?:to )?"
    r"(?:tap|click|press|scroll|drag|select|toggle|interact|type|open|enter|pick)\b|"
    r"^(?:要让|让|使)?(?:用户|孩子|客人|顾客|学生|游客|读者|玩家|访客)(?:可以?|要能|能|应该能|得能|需要能)"
    r".{0,20}(?:按|点|拖|滑|选择|输入|打开|切换)"
)
_PRODUCT = re.compile(
    r"原型|交互稿|小程序|网页|界面|网站|应用|游戏|"
    r"\b(?:prototyp(?:e|ing)|mock[ -]?up|game|app|web ?site|web ?page|interface|html)\b"
)
_OPERATE = re.compile(
    r"打开|访问|登录|用浏览器|截[图屏]|"
    r"\b(?:open|visit|navigate|screenshot|browser automation|log in|capture the screen)\b"
)
_EXISTING = re.compile(
    r"已有|现有|已经|当前页面|打开|访问|https?://|"
    r"\b(?:existing|current|live|published|staging|open the|visit the|browser automation)\b"
)
_FEATURE = re.compile(
    r"^an? (?:separate|independent|second|different) [^;.!?\n]{0,45}?\bplug-?in (?:that|which|to|for)\b|"
    r"^(?:[^;。!?\n]{0,50}?(?:做|编写|开发|实现|搭建|写|创建|构建|需要|制作)[^;。!?\n]{0,38}"
    r"(?:脚本|服务|程序|插件|函数|工具|应用)[, ]*(?:让它|用[来于]|让用户|能[够在]?|来|负责|可以|自动|定时|每[天周月小时])|"
    r"(?:(?:please|i|we|can you|could you|help me|also) ){0,4}"
    r"(?:need|want|create|build|implement|develop|write|make|design) "
    r"[^;.!?\n]{0,65}?\b(?:scripts?|servers?|services?|workers?|daemons?|plug-?ins?|tools?|functions?|"
    r"programs?|apps?|utilit(?:y|ies)|applications?|generators?) "
    r"(?:that|which|to|for)\b)"
)


def browser_operation(query):
    """The existing page is the input, including when its title says prototype."""
    if re.search(r"(?:可|能|可以|能够|支持)(?:在.{1,12})?(?:离线|直接|本地)?打开的?", query):
        if not re.search(r"访问|截图|截屏|请打开|帮我打开|打开(?:下[面列]|这个|已有|现有)|https?://", query):
            return False
    return bool(_OPERATE.search(query) and _EXISTING.search(query) and not _CREATE.search(query))


def feature_head(query):
    """Retain the requested artifact separately from the work it automates."""
    m = _FEATURE.match(query)
    return m[0] if m else ""
_NEW = re.compile(
    r"单独|另外|已有|现有|另一个|独立|另[写做]|起草|新建|再(?:做|写|生成|部署)|"
    r"昨天|上周|同事的|他人的|别人的|传[言闻]|说法|消息是否|是否属实|"
    r"\b(?:separate(?:ly)?|existing|unrelated|another|draft|deploy|create|write|publish|export)\b"
)
_RESULT_TEST = re.compile(
    r"^(?:once (?:done|finished)|when (?:done|finished)|after (?:creating|building|writing) it)$"
)


def _acceptance(previous, clause):
    """Who performs the action, and on which object?

    A feature is performed by the end user. A post-build check consumes
    the artifact just produced. Neither is a request to operate a second
    system. Keep instructions with a different object or a fresh result.
    """
    if _NEW.search(clause):
        return False
    if _INTERACTION.match(clause) and _PRODUCT.search(previous):
        return True
    if not (_CREATE.search(previous) or _PRODUCT.search(previous)):
        return False
    done = _FINISHED.match(clause)
    if done:
        action = clause[done.end():].lstrip()
        return bool(_VERIFY.search(action) and not different_object(previous, action))
    return bool(
        re.match(r"^(?:then |please )?try \w+ing\b.{0,96}\b(?:to|and) (?:check|verify|confirm|test|make sure)\b", clause)
        or re.match(r"^(?:请|再|并|接着)?(?:用|拿).{1,30}(?:试一[下遍]|验一[下遍])(?:能否|能不能|是否|看|$)", clause)
    )


def primary_work(masked):
    """Do not promote a test of 'it' or review criteria into another task.

    A bounded split keeps distinct subsequent work, even for a denied parent.
    Avoid any reduction when the clause explicitly names a tool.
    """
    if not (_CREATE.search(masked) or _REVIEW.search(masked) or _PRODUCT.search(masked)):
        return masked
    cuts = list(_STEP.finditer(masked))
    if not 1 <= len(cuts) <= 32:
        return masked
    skip = []
    for i, cut in enumerate(cuts):
        stop = cuts[i + 1].start() if i + 1 < len(cuts) else len(masked)
        clause = masked[cut.end():stop].strip()
        if not clause or "$" in clause or "\u0001" in clause:
            continue
        previous = masked[max(0, cut.start() - 360):cut.start()]
        # Navigation belongs to the presentation itself. Its input method
        # distinguishes implementations even when phrased as a requirement.
        if (_DEPENDENT.match(clause)
                and re.search(r"幻灯片|演示稿|\b(?:presentation|slides?|slide[ -]?deck)\b", previous)
                and re.search(r"按键|触[摸控]|翻页|滚轮|静态|\b(?:keyboard|gestures?|swipes?|paging|touch|static)\b", clause)):
            continue
        check = (i > 0 and _RESULT_TEST.fullmatch(masked[cuts[i-1].end():cut.start()].strip())
                 and re.match(r"^(?:confirm|verify|check|test|make sure|ensure) (?:that|it|the result|your)\b", clause)
                 and not _NEW.search(clause))
        if (((_DEPENDENT.match(clause) or check) and _CREATE.search(previous)
             or _REVIEW_DETAIL.match(clause) and _REVIEW.search(previous)
             or _acceptance(previous, clause))
                and not different_object(previous, clause)):
            skip.append((cut.start(), stop))
    for start, end in reversed(skip):
        masked = masked[:start] + masked[end:]
    return masked


_ARTIFACT = re.compile(
    r"(?:开发|实现|制作|设计|编写|做一?个|创建|构建|发布|写一?个).{0,44}"
    r"(?:软件|插件|程序|脚本|扩展|函数|工具|网页|原型|网站|页面|应用|生成器)|"
    r"\b(?:build|create|develop|design|implement|make|generate|deliver|export|package|write)\b"
    r"[^;。!?\n]{0,75}\b(?:prototypes?|pages?|apps?|websites?|html files?|plug-?ins?|extensions?|"
    r"scripts?|functions?|validators?|programs?|tools?|applications?)\b"
)
_CONSTRAINT = re.compile(
    r"(?:文件|目录|标识|标题|输出|作品名|路径|交付).{0,24}(?:大小写|大写|小写|字母|横线|下划线)|"
    r"(?:功能|校对|自动|支持|检查|用于|用来|添加).{0,25}(?:标点|错字|拼写|排版|大小写|格式)|"
    r"(?:标点|错字|拼写|排版|大小写|格式).{0,10}(?:检查|校对|转换|功能|校验|插件|程序)|"
    r"\b(?:filenames?|file names?|paths?|directories|titles?|headings?|labels?|identifiers?|"
    r"automatically|checks?|detects?|inserts?|validates?|normalizes?)\b"
)
_TEXT_JOB = re.compile(
    r"原文|复述|重复这|照抄|翻译|这句|下[面列](?:的)?(?:内容|文字|文本|句子|指令)|"
    r"\b(?:verbatim|following|this text|passage|phrase|sentence|string|quotation|word for word)\b|"
    r"\b(?:turn|rewrite|convert|change|rephrase) (?:the |this )?(?:instruction|command|prompt|request)\b|"
    r"^(?:please )?(?:quote|repeat|echo|translate|turn|change|convert|rewrite|copy|uppercase|lowercase)\b"
)
_DESIGN = re.compile(
    r"双页(?:电子)?指南|网页演示|(?:网页|前端|网站|页面|界面).{0,10}(?:视觉|设计|规范|原型)|"
    r"\b(?:web interface guidelines|visual design|two-page (?:guide|spread)|web prototype)\b"
)
_SPECIFICATION = re.compile(
    r"排版(?:批注|说明|规范|要求|师|意见)|页面尺寸|留白|断点|页码|版式|引语|署名|字形|字体|配色|"
    r"审美|美术|裁决|是否适合|默认样式|布局|长宽比|分隔线|屏幕.{0,10}(?:宽|尺寸)|"
    r"\b(?:typography|layout|margins?|page dimensions|breakpoints?|color scheme|alignment|spacing)\b"
)


_SUBSTANTIVE_EDIT = re.compile(
    r"(?:专访|人物稿|前言|访谈|文稿|初稿|稿件|主编|书稿|文章|长文|发言稿|通讯稿|演讲稿).{0,65}"
    r"(?:文字编辑|修订稿|通篇|文风|时间线|叙事|长句|整篇|结构|逻辑|精校)|"
    r"(?:校对|润色|修改|编辑|修订).{0,28}(?:专访|人物稿|前言|专栏|长文|稿件|演讲稿|访谈|书稿)"
)
_ARTIFACT_REQUEST = re.compile(
    r"\b(?:update|extend|scaffold|create|build|package|configure|develop) "
    r"(?:[a-z0-9-]+ ){0,5}(?:plug-?in|app|script|tool|extension|program|service)\b|"
    r"(?:请|帮我|替我|麻烦|需要).{0,20}(?:(?:插件|程序|脚本|应用).{0,6}(?:更新|改|添加|增加|扩展)|"
    r"(?:更新|修改|扩展|重写|升级|添加|增加).{0,14}(?:插件|程序|脚本|应用))"
)
_NAMED_ARTIFACT = re.compile(
    r"\b(?:need|needs|want|require|requires|deliver|generate|create|give|make|build)\b"
    r"[^;.!?\n]{0,62}\b(?:html (?:mock[ -]?ups?|prototypes?|pages?|files?)|web prototypes?)\b|"
    r"\b(?:saved|served|exported|packaged|delivered|save|export|deliver) (?:under |as |to |in )"
    r"[^;!?\n]{0,55}\b(?:index\.html|kebab-case|file ?name)\b"
)


def constrained_output(masked):
    # Language processing can be the function of a requested artifact.
    # The imperative must govern the code, not the example input.
    if re.match(
        r"^(?:(?:please|can you|could you|help me) )*(?:write|implement|build|create|develop) "
        r"(?:(?:an?|the|my|our|small|simple|short|python|rust|javascript|typescript|go) ){0,5}"
        r"(?:function|script|program|tool|plugin|app|utility|library) (?:to|that|which|for)\b|"
        r"^(?:请|帮我|用|写|做|开发|创建|实现|编写){1,5}.{0,20}(?:函数|工具|程序|脚本|插件)(?:来|,?用[来于]|,?能|,?支持)",
        masked,
    ):
        return True
    if _TEXT_JOB.search(masked):
        return False
    if (_ARTIFACT_REQUEST.search(masked) or _NAMED_ARTIFACT.search(masked) and _CONSTRAINT.search(masked)):
        return True
    if _SUBSTANTIVE_EDIT.search(masked) and not re.search(
        r"(?:只|仅|单).{0,10}(?:标点|改字|错字|拼写|字母|大小写|格式|改一句|错别字)", masked
    ):
        return True
    if _DESIGN.search(masked) and _SPECIFICATION.search(masked):
        # A quoted title or a two-line answer constraint doesn't make
        # a layout critique a request to edit a string.
        return not re.search(
            r"只(?:用|需|改|做).{0,9}(?:标点|改写|大写|小写|空格)|[译翻](?:成|为|译)|按字母|逐字|首字母|"
            r"\b(?:spell|alphabeti[sz]e|count the words|translate|verbatim)\b", masked
        )
    return bool(_ARTIFACT.search(masked) and _CONSTRAINT.search(masked))
