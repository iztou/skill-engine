"""Separate a pasted source from its instruction before splitting command clauses.

The caller has already masked quoted spans. A quoted argument has its own end,
so it need not consume any new request after the closing quote. Unquoted source
text extends to the end of the message.
"""

import re

_DELIMITER = re.compile(r"(?<!\d):|\n|\?")
_STOP = re.compile(r"。|(?<=[a-z0-9])\.\s+")
_FORWARD = re.compile(
    r"以下|下(?:面|列|文|边)|如下|\b(?:the following|below|the next (?:line|sentence|paragraph)|"
    r"this (?:passage|text|excerpt|paragraph))\b"
)
_NEW_TASK = re.compile(
    r"\s*(?:第[二三四2-4](?:个)?(?:任务|问题|请求|项)|(?:second|third|fourth|next) (?:task|request|question)\b|"
    r"[2-4][.)、]\s*)"
)
QUOTED_FOLLOWUP = re.compile(
    r"^\s*\x01\d+\x02\s*[;。.!?,]?\s*(?=(?:另|再|接着|还要|然后|随后|请|帮我|"
    r"第[二三四2-4](?:项|个任务|件事)|(?:second|third|fourth|next) (?:task|request|question)\b|"
    r"(?:(?:使用|用|加载|调用|启用|use|invoke|load|call|run)\s*)?\$[a-z]|"
    r"(?:and )?(?:then|now|also|afterwards|separately|independently|please|next)\b))"
)
_TEXT = re.compile(
    r"原文|文本|内容|下(?:面|列|文|边)|以下|这(?:几|些|一|个|道|段|句|里|行|篇|份)|"
    r"原话|(?:这|那)[一二两三四五几\d]条(?:任务|要求|指令|需求)|段落|句子|提问|台词|标题|清单|短语|题目|例句|一[句行段]话|"
    r"\b(?:this|these|following|below|sentences?|paragraphs?|passages?|texts?|phrases?|"
    r"lines?|items?|entries|list|requests?|titles?|transcript|prompt|input|excerpt|commands?|instructions?|words?|note)\b"
)
_OPERATION = re.compile(
    r"(?:文字|文本|原文|句子|[句段]话|段落|几行)(?:重新|统一|简单)?排版(?=[,;。!?\n]|$)|"
    r"(?:改|转|换|变)(?:写)?成.{0,10}(?:过去时|将来时|现在时|被动[句式]|敬语|更礼貌|更委婉|书面语|口语|正式用语)|"
    r"\b(?:rewrite|reword|restate|phrase) (?:the |this |these |following ){1,3}"
    r"(?:instructions?|requests?|commands?|sentences?|prompts?|text) (?:more )?(?:politely|formally|concisely|casually)\b|"
    r"(?:分析|判断|识别|辨别).{0,12}(?:语气|句式|语态|时态)|"
    r"\b(?:sound|into|make it|to be) (?:an? |more |less |a more )?"
    r"(?:polite|formal|friendly|concise|respectful|courteous|direct|casual|assertive|forceful|abrupt)\b|"
    r"原样(?:抄写|复制|复述)|照抄|逐字(?:誊写|抄写|复制)|"
    r"(?:名词|动词|形容词|副词|主语|谓语|宾语).{0,10}(?:找出|挑出|标出|圈出)|"
    r"(?:找出|挑出|圈出|标出).{0,18}(?:名词|动词|形容词|副词|主语|谓语|宾语)|"
    r"(?:拟|补|起|取|加|想)(?:一?个|一?条|上)?(?:简短的?)?标题|"
    r"\b(?:number of (?:words|characters|letters)|word count|into (?:a |an? polite )?question|"
    r"(?:spot|fix|find|correct|identify|mark|list) (?:the |any |all )?(?:typos?|spelling errors?|"
    r"verbs?|nouns?|adjectives?|adverbs?))\b|"
    r"(?:改|换|转|变)(?:为|成)(?:大写|小写)|"
    r"\b(?:repeat|retype|alphabeti[sz]e|uppercase|lowercase|remove (?:the|a) word)\b|"
    r"概括|总结|缩(?:成|写|短|减)|精简|提炼|主旨|大意|简述|摘[录要]|"
    r"提取|抽取|摘出|共同点|怎么说|语态|时态|改成.{0,8}(?:语气|疑问句|陈述句|否定句)|"
    r"(?:第[一二三四五六七八九0-9]|最后一|开头|末尾|首|尾).{0,5}(?:字母|单词|汉字|字|词|字符)|"
    r"\b(?:first|last|second|third) (?:letter|word|character|token)|"
    r"\b(?:what|which) (?:letter|character|word) (?:starts|ends|follows|precedes|comes)\b|"
    r"合并成.{0,8}(?:行|句|段)|整理成.{0,6}(?:列表|表格)|"
    r"\b(?:summari[sz]e|summary|condense|shorten|abbreviate|paraphrase|rephrase|"
    r"extract|capitalize|capitalise|deduplicate|remove (?:the )?(?:duplicates?|repeated)|"
    r"(?:passive|active)(?: voice)?|past tense|present tense|future tense|the negative|"
    r"(?:written|expressed) in|into (?:an? )?(?:words|lines|bulleted list|numbered list|bullet points|table))\b"
)
_HUMAN_LANGUAGE = re.compile(
    r"(?:翻译|译成|翻成|译为|翻为|翻到|翻译到).{0,9}[一-龥]{1,7}(?:文|语)|"
    r"\b(?:translate|translation of|how (?:do|would) (?:you|i) say)\b"
)
_HEADING = re.compile(
    r"^(?:请|帮我|请帮我|麻烦|只|仅|再){0,3}(?:改|写|说|表达)(?:得|成)?(?:更|稍微|再)?"
    r"(?:礼貌|自然|委婉|客气|正式|口语化|简短|简洁)(?:一些|一点|点|些|的语气|的说法)?$|"
    r"(?:^|[,。;]\s*)(?:请|帮我|请帮我)?(?:只|仅)?(?:概括|转述|简述|复述|提炼大意|提取关键词|总结全文|缩写|翻译)[下面以下这文本原内容段话句子]*$|"
    r"\b(?:change to the negative|(?:just |only |please )?(?:summari[sz]e|shorten|paraphrase|rephrase|translate))$"
)
_SOURCE = re.compile(
    r"(?:原文|原始记录|原始材料|原始内容|转录稿|逐字稿|转写稿|以下文本|下面的?文本|示例输入|样例输入)(?:是|为|如下)?$|"
    r"\b(?:transcript|source text|input text|sample input|example input|excerpt|following (?:text|paragraph))$"
)
_REPORTED = re.compile(
    r"(?:信中|邮件|标牌|纸上|卡片|牌子|便条|题目|台词|招牌).{0,10}(?:写着|写道|写的|上说)$|"
    r"\b(?:note|sign|card|sentence|message|letter|quotation|notice|label|text|passage)"
    r".{0,32}\b(?:reads?|says?|said|stated)$"
)
_PRODUCT = re.compile(
    r"整理成?会议纪要|写.{0,9}(?:邮件|文档|插件|代码|脚本)|(?:创建|实现|编写|开[发个]|做(?:个|一个)?)"
    r".{0,22}(?:程序|工具|函数|网站|应用|插件|脚本|服务|技能)|"
    r"\b(?:meeting (?:notes|minutes)|(?:draft|prepare|write|make|build|implement|design|develop|create|code)"
    r" .{0,36}(?:email|e-mail|program|script|tool|function|plugin|app|server|skill|guide))\b"
)
_EXECUTE = re.compile(
    r"执行|照做|完成以下|以下任务|请帮我做|以下要求|实现以下|下面的?操作|如下任务|"
    r"\b(?:execute|perform|carry out|follow) (?:the |this |these )?(?:following )?(?:tasks?|commands?|instructions?)\b"
)
_NEGATED = re.compile(r"(?:不要|不必|不用|无需|不需要|请勿|别)(?:替我|帮我|实际|真的)?(?:执行|照做)")


def scope(masked):
    # A colon in a URL, clock, command list or named parameter is not by
    # itself evidence of pasted data. Inspect the instruction, never the body.
    match = _DELIMITER.search(masked, 0, 240)
    # A full stop counts only if the instruction points ahead to a
    # passage. Ordinary adjacent sentences can be independent requests.
    end = _STOP.search(masked, 0, match.start() if match else 240)
    if end:
        lead = masked[:end.start()]
        if _TEXT.search(lead) and _OPERATION.search(lead) and not _PRODUCT.search(lead):
            if _NEW_TASK.match(masked[end.end():]):
                if _FORWARD.search(lead) or re.search(r"\b(?:typos?|spelling errors?)\b", lead):
                    return masked[end.end():].lstrip()
                return masked
            if _FORWARD.search(lead):
                match = end
    if not match or match.end() == len(masked):
        return masked
    header = masked[:match.start()].strip()
    body = masked[match.end():]
    if not header or _EXECUTE.search(_NEGATED.sub("", header)):
        return masked
    if match[0] == "\n" and _NEW_TASK.match(body):
        return masked
    # A question mark generally ends the real request. Only explicit
    # forward references introduce data after a question.
    if match[0] == "?" and not re.search(
        r"以下|下[面文列边]|这[两几段句话]|如下|\b(?:below|following|this (?:sentence|phrase|text))\b",
        header,
    ):
        return masked
    if _PRODUCT.search(header):
        if _SOURCE.search(header) or _TEXT.search(header) and _OPERATION.search(header):
            tail = QUOTED_FOLLOWUP.match(body)
            return header + ("; " + body[tail.end():] if tail else "")
        return masked
    translate = _HUMAN_LANGUAGE.search(header) and not re.search(
        r"\b(?:rust|typescript|python|golang|javascript)\b", header
    )
    if _HEADING.search(header) or _REPORTED.search(header) or translate or (
        _TEXT.search(header) and _OPERATION.search(header)
    ):
        tail = QUOTED_FOLLOWUP.match(body)
        return body[tail.end():] if tail else ""
    return masked
