"""Request scope for the negotiated router. Never store a user's example or rewrite their task."""

import re

from . import coordination, deliverables, payload, relations

# Apostrophes inside English words are not quotation marks. Keep code identifiers
# in backticks available to the domain matcher when they are actual arguments.
QUOTED = re.compile(
    r"""“[^”]*”|「[^」]*」|『[^』]*』|《[^》]*》|‘[^’]*’|"[^"\n]*"|(?<![a-z0-9])'[^'\n]+'(?![a-z0-9])|`[^`\n]+`"""
)
_RETRACT = re.compile(
    r"(?:最后|上)一(?:个任务|个请求|项|件事|条)(?:先|就)?(?:取消|作废|算了|撤回|不做[了]?)|"
    r"(?:取消|撤回|撤销|跳过)(?:最后|上)一(?:个任务|个请求|项|件事|条)|"
    r"(?:刚才|刚刚|前面|之前|上面|上一|刚提|原来|刚说|先前|那[个条项]|这个|以上)(?:的|说的|提的|所有|一|几|条|个|项|份|步|整段){0,4}"
    r"(?:要求|请求|任务|操作|安排|指令|需求|委托|事情|计划|那些|那件事|说法)(?:全[部都]?|都|先|暂时|现在|已经|就|我)?"
    r"(?:取消|撤[回销]|作废|算了|忽略|不用[做管]|别做|不需要|不必[做管])|"
    r"(?:取消|撤回|撤销|忽略|作废|不用管)(?:掉|我)?(?:刚才|先前|之前|上面|上一|前面|原来|以上|那)"
    r"(?:的|说的|所有|一|几|条|个|项){0,4}(?:要求|请求|操作|任务|指令|计划|需求|安排)|"
    r"\b(?:cancel|drop|forget|disregard|ignore|withdraw|scratch|retract|skip|never mind)"
    r" (?:(?:my|our|the|all|that|this|those|these|last|above|previous|earlier|original|whole|entire|prior) ){1,5}"
    r"(?:requests?|orders?|tasks?|instructions?|plans?|assignments?)\b|"
    r"\b(?:scratch that|never ?mind(?: that)?|no longer need (?:that|this|it)|cancel that)\b|"
    r"(?:算了|作废|撤回|先不[做写查弄]了|不用[了啦]|取消吧)(?=\s*[,;。.!?\n]|$)"
)
_LAST = re.compile(r"\blast\b|(?:最后|上)一(?:个任务|个请求|项|件事|条)")
_UNIT = re.compile(r"[。;!?\n]+|(?<=\w)\.\s+|, *(?:另(?:外)?|再|然后|(?:and )?then\b|also\b)")
_WITHDRAWAL_PREFIX = re.compile(
    r"(?:^|[,;。.!?\n])\s*(?:(?:请|现在|先|我|那就|还是|全部|都|就|actually|please|ok|but)\s*){0,3}$"
)
_RESUME = re.compile(
    r"\b(?:but|instead|now|just|only|separately)\b|改为|改成|现在|只[需要]|另外|不过|但是|[;。!?，,\n]|(?<!\d)\.\s+"
)
_SUBJECT = re.compile(
    r"(?:[。;.!?,]\s*)(?:正文引用|仅仅?是背景|(?:它|这|此|该)?(?:标题|主题|例句|题目|内容|名字)(?:是|叫|为|里)|"
    r"(?:(?:the|its|their|our) )?(?:title|heading|subject|description|caption|label|example|transcript)"
    r" (?:mentions?|reads?|says?|includes?|is about|refers? to))[^;。.!?\n]*"
)
_BACKGROUND_LABEL = re.compile(
    r"^(?:背景(?:信息)?|context|background)\s*:(?:(?!\.\s)[^;。!?\n]){1,240}(?:[;。!?\n]+|\.\s)\s*(?=\S)"
)
_TOPIC_LABEL = re.compile(
    r"^[^$,。;!?\n]{1,52}?(?:只?是(?:我们|今天|昨天|昨日|本次|周会|例会|会[上议]){0,3}的?"
    r"(?:讨论)?(?:主题|议题|话题)| (?:is|was) (?:just )?(?:the |our |today's |yesterday's )?"
    r"(?:meeting |discussion )?(?:topic|subject|agenda item))(?:[;。!?\n]|\.\s)\s*(?=\S)"
)
_CONTENT_DETAIL = re.compile(
    r"(?:[,;。!?\n]|\.\s+)\s*(?:顺带|记得|务必|里面|文中|正文中|also |please )?"
    r"(?:提到|提及|提一下|mention\b|include a reference to\b|refer to\b|make (?:a )?mention of\b)"
    r"(?:(?!\.\s|另外|还要|再请|\band (?:also|then)\b)[^,;。!?\n]){1,140}(?=[,;。!?\n]|\.\s|$)"
)
_INCLUDED_LIST = re.compile(
    r"((?:一封|一份|这封|这份)[^;。!?\n:]{0,18}(?:邮件|通知|备忘录|报告|信函))"
    r"[,;]\s*(?:里面|其中|正文里|里面要|信里|文中)(?:要|请|需要)?(?:写上|列出|包括|包含|列明)"
    r"[^:;。!?\n]{0,20}:(?:(?!另外|还要|再请|然后|并且)[^;。!?\n]){1,240}(?=[;。!?\n]|$)"
)
_BOUND_COMMAND = re.compile(
    r"((?:^|(?<=[;。.!?\n]))\s*(?:请(?:帮我)?|please )?(?:使用|用|启用|调用|use|invoke|run|call)\s*"
    r"(?:\$[a-z][a-z0-9_.+-]{0,98}[a-z0-9_-]|\u0001\d+\u0002)\s*"
    r"(?:(?:来|去)?(?:完成|处理|执行)(?:以下|下面|这个|这项|后面|接下来)(?:的)?(?:任务|工作|操作|要求)|"
    r"for (?:this|the following)(?: task| request)?)?)"
    r"(?:[;。!?\n]|\.\s+)\s*"
    r"(?!(?:另|还请|再请|然后|(?:also|then|separately|independently|instead)\b|\$|"
    r"(?:请)?(?:使用|调用|用|use|invoke|call)\s*(?:\$|\u0001)))"
)
_REPLY_FORMAT = re.compile(
    r"[。!?\n]\s*(?:只|仅)(?:需|要)?(?:给我?|回[复答]?|说|列)(?:简短的?)?"
    r"(?:交接|交付|验收|操作|制作|命名|打包)(?:建议|要点|约定|口径|注意事项)[。.!?]?\s*$|"
    r"[,;。!?\n]\s*(?:最后|只|仅)?(?:给我|回复?|说|写|告诉我|用)一(?:句话?|行|条)(?:简短的?)?"
    r"(?:交付|交接|操作|命名|打包)?(?:建议|约定|规则|要点|结论|回答|说明)[。.!?]?\s*$|"
    r"[,;。.!?\n]\s*(?:(?:事后|完成后|结束后|做完后|最后)?(?:只|仅)(?:需|要)?(?:回[答复]?|说|输出|返回)|"
    r"(?:when (?:done|finished),? )?(?:only|just) (?:respond|reply|answer|print|say|return)(?: with)?)"
    r"\s*[: ]*\u0001\d+\u0002\s*[。.!?]?\s*$"
)
_ENCLOSING = re.compile(
    r"这(?:几个字|些字|句话|段文字).{0,15}(?:放进|放入|放在|包在).{0,10}(?:括号|引号|星号|书名号)|"
    r"(?:括号|引号|星号|方括号|中括号|书名号|双引号|尖括号).{0,8}(?:包|括|圈|夹)|"
    r"(?:前面?|后面?|开头|结尾|两边|两侧).{0,9}(?:加|补|插).{0,8}(?:星号|符号|括号|引号|空格|字符|字母|标点)|"
    r"\b(?:wrap|enclose|surround|put|prefix|suffix|insert|add)\b.{0,70}"
    r"\b(?:parentheses|quotes?|brackets?|braces|asterisks?|hyphens?|quotation marks?|"
    r"star (?:before|after)|prefix|suffix)\b"
)
DATA_HEAD = re.compile(
    r"\b(?:put|use|combine) (?:the following|these) .{0,28}(?:expressions|terms|words|phrases) "
    r"(?:in|into|to form) (?:one|a single|a) sentence\b|"
    r"(?:复制|照抄|转发|复述).{0,12}(?:不用|无需|不要|别).{0,8}(?:执行|操作|照做|去做)|"
    r"(?:识别|判断|找[出到]|指出|划出|标出|圈出).{0,24}(?:主语|宾语|谓语|定语|语态|时态)|"
    r"(?:这|把|将|后面|下面).{0,26}(?:命令|指令|句子|文字|标题|文本).{0,8}(?:改|换|转)(?:为|成)(?:大写|小写)|"
    r"\b(?:does|did|how often|how many times)\b.{0,14}\b(?:words?|terms?|names?|letters?)\b"
    r".{0,70}\b(?:occur|appear|show up|repeat|mentioned|used)\b|"
    r"(?:照抄|抄写|朗读|逐字复述|照读|原样输出|只读出).{0,14}(?:句|内容|段|字|文字|题|原文|台词|短语|文本)|"
    r"\b(?:copy|read|repeat|retype|recite|transcribe|echo|rephrase)\s+(?:(?:the|this|these|following|next) ){1,3}"
    r"(?:text|content|words?|sentences?|passage|phrase|lines?|label|quote|paragraph)\b|"
    r"听写(?:题|练习)|病句(?:练习|修改|纠错|训练|$)|简繁(?:体)?转换|繁简(?:体)?转换|(?:改成|换成|转成|转为|写成)(?:繁体|简体)字?|"
    r"按(?:拼音|首字母|音序|部首|笔画数?|字典序|长度).{0,12}(?:排|分组)|"
    r"(?:倒着|倒过来|反过来|反向)(?:读|写|抄|念|拼|排)|"
    r"(?:加|补|删|去|换|改).{0,5}(?:叹号|问号|省略号|破折号|冒号|感叹号|句号|逗号|标点)"
)
_LANGUAGE_OBJECT = re.compile(
    r"句子|短语|标签|这[个几]词|示例|字[符串]|字样|单词|一[行段句]话?|文本|台词|菜单|选项|工单|清单|卡片|"
    r"词卡|白板|课程|课名|标题|名称|编号|成语|这[段几]话|口令|问你一个词|书签|例子|"
    r"\b(?:phrase|words?|strings?|identifier|labels?|sentences?|cards?|signs?|instruction|utterance|"
    r"spelling|punctuation|ticket|glossary|example|quotation|items?|list|titles?|caption|initials?)\b"
)
_LANGUAGE_OPERATION = re.compile(
    r"首[字尾](?!相接|连接)|[最末]后?一?个字|第.{1,3}个字|倒[着序]|笔画|加.{0,6}标点|"
    r"拼音(?!\s*(?:mcp|api|输入法|服务|转换器|解析器|插件|接口))|部首|汉字|繁简|简繁|简体字|繁体字|"
    r"取第[一二三四五0-9]|一共.{0,10}[几多]|只[写回报].{0,10}(?:编号|序号)|(?:还剩|还有|剩下)几[项个条种步张]|"
    r"\b(?:without (?:a |the )?(?:hyphen|dash|spaces?|punctuation)|subject and predicate|"
    r"direct object|indirect object|predicate|part of speech|singular form|plural form|rhym\w+|"
    r"first letter|last letter|first word|last word|middle card|longest word|shortest word|"
    r"replace .{0,28}(?:spaces?|slashes|commas?|hyphens?|symbols?|semicolons?|punctuation))\b"
)
_ENUMERATION = re.compile(
    r"(?:白板|清单|菜单|列表|工单|词卡|卡片|标签|选项|课程|课名|题目|标题|课程名称|堂课)"
    r".{0,55}(?:叫|一个是|写着|[二两三四五六七八九十0-9][项张个条]|[①②③④]|分别是)|"
    r"\b(?:the|our|these|following) (?:cards|labels|titles|choices|phrases|sentences|signs)\b"
)
_IDENTIFIER_EDIT = re.compile(
    r"\b(?:snake_case|kebab-case|camelcase|pascalcase|lowercamelcase)\b.{0,24}"
    r"\b(?:to|into|instead of|from)\b|\b(?:to|into|as) (?:snake_case|kebab-case|camelcase|pascalcase)\b"
)
_FORMAT_MODIFIER = re.compile(r"排版(?=仓库|项目|团队|小组|部门|组员|同事|组)")
_VISUAL_RESULT = r"(?:网站|网页|页面|界面|首页|原型|前端代码|海报|画册|宣传册|幻灯片)"
_VISUAL_WORK = re.compile(
    r"(?:做(?:一?[个套款张份版]|出)|制作|搭建|开发|构建|设计|实现|创建|生成|绘制|交付)"
    rf"[^,;。!?:\n]{{0,36}}{_VISUAL_RESULT}(?=[,;。!?\n]|$|需要|要有|并)|"
    rf"排版[^,;。!?:\n]{{0,32}}(?:融入|落实到|应用到|应用于)[^,;。!?:\n]{{0,24}}{_VISUAL_RESULT}"
)
_SCENARIO = re.compile(
    r"\b(?:suppose|imagine|assume|in (?:my|this|the|our) (?:story|puzzle|riddle|example)|"
    r"takes? \d+ (?:minutes?|hours?|days?)|one day later|a week later)\b|"
    r"(?:^|(?<=[,。;!?\n]))\s*(?:现在|我们)?假[如设]|有一道题|应用题|故事里|这段话|求职者说|谜[语面]|算一算|如果.{0,25}[0-9]+(?:分钟|小时|天)"
)
_ARITHMETIC = re.compile(
    r"\b(?:how (?:long|many|much)|what (?:time|day|date|fraction|percentage|number)|"
    r"which (?:day|date|month)|total time)\b|还剩|几[个件项天步条时分]|总共|合计多少|一共多少|周几|星期几|多少分钟"
)
# A short statement of where the answer will be used is not a second
# deliverable. Keep any later sentence or independent request in scope.
_ANSWER_USE = re.compile(
    r"[,;。.!?\n]\s*(?:(?:本次|这段|你的)?(?:答复|回答|结果)?(?:仅|只)(?:作(?:为)?|供)(?![出业])|"
    r"(?:the|your|this) (?:answer|reply|response|result) is (?:only |just )?for )"
    r"(?:(?!另外|再请|还要|并且|\band (?:also|then)\b)[^,;。.!?\n]){1,48}(?=[;。.!?\n]|$)"
)
_REPORTED = re.compile(
    r"(?:(?:有人|同事|客户|用户|对方|顾客|他|她|老师|甲方|上司|领导)(?:只|仅)?说|"
    r"声称|宣称|网传|据说|写道|传言[是说]?|传闻[是说]?|"
    r"\b(?:claims?|claimed|says|asserts|stated|alleges|insists|heard that))\s*:?\s*\u0001\d+\u0002"
)
# These operations are about the wording. They take precedence over a domain
# action occurring inside the supplied example, including a list of imperatives.
_REPHRASE_COMMAND = re.compile(
    r"\b(?:turn|rewrite|convert|change|rephrase)\b.{0,35}\b(?:instruction|request|command|prompt|statement)\b"
    r".{0,160}\b(?:into|as) (?:an? )?(?:statement|question|yes.or.no question|command|polite (?:request|question))\b"
)
_GRAMMAR = re.compile(
    r"首字母缩写|语文题|(?:几|多少)个?(?:英文|中文|英语|汉语|日文)?(?:词(?:语|组)?|单词|字母|汉字)(?!典)|"
    r"(?:以下|下[面列]|这些|这几[个行项]|如下|按长度|按原顺序).{0,18}(?:列表|短语|字串|句子|词语|字符串|单词|标题)"
    r".{0,17}(?:排序|排列|分隔|标点|去重|不变)|"
    r"\b(?:reverse|sort|reorder|shuffle|alphabeti[sz]e|rearrange|extract|deduplicate|capitalize)\b"
    r".{0,32}\b(?:words?|phrases?|sentences?|letters?|strings?|characters?|initials?|lines?)\b|"
    r"(?:改成|改为|整理成|转成|用|换成|合并成).{0,13}(?:空格|换行|顿号|逗号|分号|制表符|单行).{0,10}(?:分隔|一行|文字|列表|输出|隔开)|"
    r"成语接龙|语法[题练课]|词性|反义词|同义词|近义词|间接引语|直接引语|"
    r"改[成为写].{0,7}(?:反问句|祈使句|疑?问句|肯定句|否定句|陈述句|被动句|主动句|感叹句)|"
    r"(?:词组|短语|字样|例句|字面|文字游戏|拼写|标点符号|两串文字|哪[个一]个?[字词](?!段|体)|这[几两一]?句|"
    r"对白|对话里|标签上的|句子中|字符[串数]|主[谓语]|动词|名词|量词|形容词|副词)"
    r".{0,40}(?:哪|什么|几个|更长|更短|相同|意思|不同|差在|顺序|字数|怎么读|抄|指的是|提出|圈|标出|找出|是什么)|"
    r"(?:挑|找|圈|抄|写|提取|指出|标记|数|选)(?:一?下|出|起|上)?.{0,14}"
    r"(?:动词|名词|形容词|副词|量词|主语|谓语|宾语|汉字|声调|拼音|第.{1,3}(?:个字|个词)|之间的那一项)|"
    r"\b(?:(?:grammar|spelling|punctuation|vocabulary|language|reading comprehension) (?:quiz|exercise|test|"
    r"question|worksheet|class|practice)\b|parts? of speech|indirect speech|reported speech|"
    r"(?:what|which|where|find|identify|underline|circle|mark|pick|extract)\b.{0,45}"
    r"\b(?:verbs?|nouns?|adjectives?|adverbs?|prepositions?|pronouns?|subject|tense|syllables?|imperatives?)\b)"
)
_QUOTE_JOB = re.compile(
    r"(?:这几个字|单词|词组|短语|几个词|这句话|这里的|句子里|词语|文字|字面).{0,15}"
    r"(?:意思|顺序|颠倒|换|变|改|表达|用法|是谁|怎么|指的|说法|词|字母|念|发音|读|位置|是指)|"
    r"(?:换个说法|造[个一]?句|(?:写进|放进|放在).{0,8}(?:句|括号|引号)|用.{0,9}词表达|粗体|加粗|斜体|下划线|"
    r"颠倒|反过来|抄写|变成反问|改写成反问|几(?:个)?词|多少个词|缩写|音节|词序)|"
    r"\b(?:word counts?|initials?|vowels?|consonants?|an? (?:imperative|statement)|(?:in|into) (?:a|one) sentence|"
    r"in (?:bold|italics|boldface)|boldface|italicize|underline|acronym|"
    r"(?:remove|strip|add) (?:the )?(?:quotes|punctuation|quotation marks)|"
    r"(?:first|last|second|longest|shortest) (?:words?|characters?|letters?)|"
    r"(?:have|include|contain)s? (?:an? )?(?:space|hyphen|dash|comma|colon|period|question mark))\b|"
    r"(?:翻译|译一下|怎么译|怎么翻|怎么说|怎么读|如果换成|如何表达|"
    r"改得|改[写为成].{0,15}(?:委婉|礼貌|简短|自然|更正式|通顺|口语|疑问|陈述|否定)|语序|多[多少]个字|多少词)|"
    r"\b(?:how (?:would|do|can) (?:i|you|we) (?:say|write|spell|pronounce|translate)|"
    r"(?:which|what|who)\b(?! (?:it|the (?:function|program|method)) does\b)"
    r"[^;.!?\n]{0,30}\b(?:more|fewer|most|fewest|longer|shorter|letters|words|syllables)\b|"
    r"(?:into|as|to) (?:a |an )?(?:question|command|statement|negative|passive|imperative)|"
    r"replace .{0,45} with|(?:change|make|rewrite).{0,35}(?:polite|formal|past tense|passive|concise|uppercase|lowercase)|"
    r"capital letter|word order|grammatically correct)\b|"
    r"回(?:复)?(?:我|给我)?一?句|说一?句|(?:其余|其他|剩下).{0,4}字.{0,6}(?:不动|不变|保留)|"
    r"(?:只|仅|原样|照着|逐字|直接).{0,5}(?:抄|摘|读|重复|返回|复述|回答|输出|打印|回复|说|写出|替换|换成)|"
    r"(?:改|变|换|替换|转|写)成.{0,10}(?:字|语气|句|时态|说法|格式|拼音)|"
    r"(?:哪[个一]|谁|哪个人|哪只|哪张|第几个|最[左右]|之间|抄出).{0,26}(?:说|提到|提出|请求|要求|标签|词|字|项|行|写着)|"
    r"(?:[字词]串|字面|这[几两一]?[句段行]|字符串|例句|短语|题目|引号|台词|对[白话]|两串文字|词语|成语|标签|找不同)"
    r"[^。;!?\n]{0,32}(?:换|替|改|保留|提取|找|字|词|意[思义]|相同|区别|不同|差|抄|读|排列|是不是|是否|先后|出现|多长|顺序)|"
    r"\b(?:in (?:this|the) (?:line|sentence|phrase|word|quote|instruction)|which (?:speaker|word|letter|label)|"
    r"(?:is|was) (?:the )?(?:speaker|author) (?:asking|requesting|telling)|(?:asking|question) about spelling|"
    r"(?:only|just) (?:reply|say|answer|respond|return|output|print|repeat)|"
    r"(?:phrase|word|letter|character|punctuation|mark|label|text|string|sentence|line|prefix|suffix)s?"
    r"\b.{0,33}\b(?:between|inside|longer|shorter|before|after|stands? for|means?|share|match|differ|contain|appears?|end|start|occur)|"
    r"(?:spell|recite|rephrase|paraphrase|rhyme|transcribe|pluralize|capitalize|punctuate|hyphenate|anagram))\b"
)
_BUILD = re.compile(r"开发|实现|编程|写(?:一?个)?(?:脚本|程序|函数|插件)|\b(?:build|develop|implement|code|test|debug)\b")
_SYSTEM = re.compile(r"编辑器|程序|界面|插件|函数|脚本|引擎|(?:editor|app|script|function|validator|plug-?in|parser)\b")

# Text used as an argument and text quoted for execution have different
# routing rights. Keep code symbols, explicit tools, and quoted instructions
# the requester actually wants performed. Other prose is data for the model.
_EXECUTE = re.compile(
    r"(?:执行|照做|完成|照着做|照办|按以下要求|按这条指令|照这个要求|实际操作|调用|使用|启用)"
    r"(?:下面的?|以下的?|这[个项条份]|任务|操作|步骤|命令|指令|技能|要求|工具|内容|请求|一下|[:\s]){0,6}$|"
    r"\b(?:perform|do|carry out|execute|act on|follow|run|invoke|call|use|load)"
    r"(?: (?:the|this|following|task|command|instruction|request|skill|tool)){0,5}\s*:?\s*$"
)
_NAME_OR_ID = re.compile(
    r"^(?:[$a-z][a-z0-9_./:$+#-]{0,60}|(?:gpui kit|qwen work|deepseek tui|open design|claude code|"
    r"react native|model context protocol))$"
)
_GIVEN = re.compile(
    r"(?:题[目名]|标签|名[字称]|工单|标题|句子|例句|词语|口号|原文|主题|字样|写着|写的[是叫]|说|提到|转述|"
    r"\b(?:reads?|said|says?|called|named|labelled|titled|quote|line|word|phrase))"
    r"(?:叫[作做]?|为|是|里|上|内容|写着|写了| is|[:\s]){0,5}$"
)
_ATTRIBUTION = re.compile(
    r"^(?:刚才|之前|前面|我刚才|我刚刚|我说|以上|那句|the previous|earlier|i said).{0,160}?"
    r"(?:在念|念的|读的|只是|就是|是在读|was (?:only |just )?(?:quoting|reading))"
    r".{0,14}(?:标题|例句|原文|内容|句子|台词|示例|工单|title|caption|label|sign|example|quote)[^。;!?.,\n]*"
)
_PREFACE = re.compile(
    r"^(?:请|我要|想|麻烦|帮我|给我|有|这里有|本次|今天|这次|我有|下面|以下|一共|还|给|做|看|处理|回答|确认|核对|需要){0,5}"
    r"(?:两|二|三|四|[2-4])(?:件|个|条|份|项)(?:评审意见|交接|内容|需求|问题|任务|工作|事情?|交付物|疑问|请求)"
    r"(?:要做|待确认|想请教|想问|要处理|要确认)?\s*[:。!;,]\s*(?=\S)"
)
_CHECK_CLAIM = re.compile(
    r"核实|核查|查证|求证|辟谣|考证|查.{0,10}(?:靠不靠谱|对不对|真假|真伪|属实)|"
    r"\b(?:fact[ -]?check|verify (?:the |this |a )?(?:claim|statement|assertion)|check (?:if|whether).{0,32}true)\b"
)
VERIFY_COMMAND = re.compile(
    r"(?:^|[;。!?\n]|\.\s+)\s*(?:"
    r"(?:请|帮我|麻烦|先|再){0,3}(?:核实|核查|查证|求证|考证|事实核查)|"
    r"(?:(?:please|could you|would you|can you|also|then) )*"
    r"(?:fact[ -]?check|verify (?:the |this |a )?(?:claim|statement|assertion))\b)"
    r"(?!\s*这个?(?:词|单词|术语|短语))"
)
_READING = re.compile(
    r"同音|谐音|(?:一个|四字|用|哪[个条]|含义).{0,4}成语|(?:汉字|拼音|拉丁字母|中文写|英文写).{0,10}(?:挑|选|找|抄|圈)|"
    r"原句|首尾.{0,10}(?:都算|都发|包括)|共用.{0,10}(?:字(?!体|形|库|典|段|节)|前缀|后缀)|"
    r"\b(?:homophones?|synonyms?|antonyms?|rhymes?|idioms?|vowels?|consonants?)\b"
)
_QUOTE_REASONING = re.compile(
    r"星期几|周几|(?<![那这])几(?:点|分|成|张|个|次|页|步|米)|还剩|相差|最[早晚]|先后顺序|原句|往[后前]|"
    r"(?:同一(?:件事|种含义|个意思|方向|个方向)|同样|相同|一致|一样|反过来|字面|分成|换行|两行|哪一[项句张步页]|方向吗|顺序吗)|"
    r"\b(?:who|what follows|which (?:one|person|character|day|card|label)|how (?:many|much|long)|"
    r"what (?:time|day)|same (?:thing|meaning)|imply|conclude|infer|according to|past tense)\b"
)

# A topic such as "minutes" or "sprint" can be data in a short problem.
# Require both quantities and a question about the arithmetic. Domain-specific
# measures (story points, fees in a spreadsheet, etc.) need their own evidence.
_DURATION = re.compile(
    r"\b\d{1,2}:\d{2}\b|[0-9一二两三四五六七八九十百半]+个?(?:分钟|小时|点钟?|天|秒钟?)|"
    r"\b(?:\d+|one|two|three|four|five|ten|half)[ -](?:minutes?|hours?|seconds?|(?:working |business )?days?)\b"
)
_DURATION_ASK = re.compile(
    r"换算成(?:秒|分钟|小时)|\b(?:total (?:number of )?(?:minutes?|seconds?|hours?)|"
    r"(?:convert|turn|express)\b.{0,42}\b(?:to|as|into|in) (?:minutes?|seconds?|hours?))\b|"
    r"多[久长]|几(?:分钟|小时|点)|多少(?:分钟|小时|时间|天|秒)|(?:实际|净|共计|还剩).{0,9}(?:用时|时长|时间)|"
    r"\b(?:how (?:long|many (?:minutes|seconds|hours|(?:working |business )?days)|much time)|what time|total duration)\b"
)
_REORDER = re.compile(
    r"(?:词语?|标签|短语|名称|卡片).{0,30}(?:从.{1,4}到.{1,4}|排序|排列)|"
    r"\b(?:sort|rearrange|order|rank|reorder) (?:all |these |the |following |given |below |listed )*"
    r"(?:labels|names|words|phrases|strings|terms|cards)\b"
)
_DEFINITION = re.compile(
    r"(?:^|[.?!]\s+)what (?:does|do) [a-z0-9.-]{2,12} stand for[?.]?$|"
    r"(?:用.{1,6}句话|简单|通俗).{0,12}(?:解释|说明).{0,60}(?:区别|差别|不同|含义)|"
    r"\b(?:explain|describe|what(?:'s| is)) (?:the )?(?:distinction|difference) (?:between|in)\b"
)
_LANGUAGE = r"(?:english|french|german|spanish|italian|chinese|japanese|portuguese|korean|russian|arabic)"
_TERM_QUESTION = re.compile(
    r"^(?:请|帮我|麻烦){0,3}(?:解释|说明)(?:一下)?\s*…\s*的?(?:含义|意思)$|"
    r"^what does (?:the (?:word|term) )?[a-z][a-z0-9.-]{1,48} mean$|"
    r"(?:[中英日法德俄意韩西葡汉][文语]|普通话|西班牙语|葡萄牙语|阿拉伯语)"
    r"(?:里|中)?(?:一般|通常|应该|该)?(?:怎么|如何)(?:说|讲|叫|表达|翻译)"
    r"(?:(?:才|更|比较|最)?(?:地道|自然|准确))?(?:呢|呀)?$|"
    rf"\bhow (?:do|would|can) (?:you|i|we) (?:say|translate) [^;.!?\n]{{1,72}} (?:in|into) {_LANGUAGE}$|"
    rf"\bwhat(?:'s| is) (?:an? |the )?{_LANGUAGE} (?:term|word|translation|equivalent) "
    r"(?:of|for) [^;.!?\n]{1,72}$"
)
# Match the supplied value as well as the target notation. A script, form or
# document that happens to use digits or number words is a different request.
_NUMBER_WORD = (
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
    r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"hundred|thousand|million|billion|trillion|and|point|minus|negative)"
)
_DIGITS = r"\d零〇一二两三四五六七八九十百千万亿兆壹贰叁肆伍陆柒捌玖拾佰仟"
_NUMERAL_CONVERSION = re.compile(
    r"(?:请|帮我|麻烦|只|仅){0,3}(?:把|将)?\s*(?:(?:人民币|(?:中文)?大写的?|金额|阿拉伯数字)\s*){0,3}"
    rf"(?:…|[-+负]?[{_DIGITS}][{_DIGITS}元圆角分整正点., ]{{0,71}})\s*"
    r"(?:(?:改写|转换|转写|换|写|改|转)(?:成|为)\s*(?:阿拉伯数字|数字|(?:中文|人民币)?大写(?:金额|数字)?)|"
    r"用(?:阿拉伯数字|数字|中文大写)表示)|"
    r"(?:(?:please|could you|can you|would you) ){0,2}(?:write|express|convert|rewrite)\s+(?:the number )?"
    rf"(?:…|[+-]?\d[\d,.]{{0,48}}|{_NUMBER_WORD}(?:[ -]{_NUMBER_WORD}){{0,31}})"
    r"\s+(?:in|into|to|as|using) (?:digits|words|figures|(?:arabic |roman )?numerals)"
)
_SUBSTANTIVE = re.compile(
    r"根据.{0,10}(?:代码|仓库|数据|附件)|整理.{0,12}纪要|生成|统计|实现|编写|排期|冲刺规划|项目计划|工期|"
    r"\b(?:write|design|build|compile|prepare|implement|generate|draft|configure|schedule|analy[sz]e|"
    r"refactor|source code|dataframe|sql|pandas|pert|story points|from (?:the )?(?:repository|repo|files?))\b"
)


def quoted_arguments(masked, restore):
    if "\u0001" not in masked:
        return masked

    def argument(match):
        prefix = masked[max(0, match.start()-55):match.start()]
        quote = restore(match[0])
        if quote == match[0]:
            return quote
        value = quote[1:-1].strip()
        if _GIVEN.search(prefix):
            return "“…”"
        if "$" in value and (_EXECUTE.search(prefix) or
                             (re.search(r"(?:用|通过|with|via|using)\s*$", prefix)
                              and _NAME_OR_ID.fullmatch(value))):
            # Restore only executable identifiers or an explicit quoted order.
            # A quoted subject, transcript or name remains inert.
            return value
        if _EXECUTE.search(prefix) or _NAME_OR_ID.fullmatch(value):
            return match[0]
        if quote.startswith("`") and not re.search(r"\s", value):
            return match[0]
        return "“…”"

    return re.sub(r"\u0001\d+\u0002", argument, masked)


def mask(query):
    """Keep quoted data intact across exclusion, cancellation and segmentation."""
    if "\u0001" in query or "\u0002" in query:
        return query, lambda x: x
    quoted = []

    def restore(text):
        return re.sub(r"\u0001(\d+)\u0002", lambda m: quoted[int(m[1])], text)

    def protect(match):
        quoted.append(restore(match.group()))
        return f"\u0001{len(quoted)-1}\u0002"

    if "“" in query and query.count("“") > 1:
        # Collapse nested curly quotes inside-out without recursive regexes.
        for _ in range(6):
            query, n = re.subn(r"“[^“”]*”", protect, query)
            if not n or "“" not in query:
                break
    return QUOTED.sub(protect, query), restore


_TOPIC = re.compile(
    r"纪要|会议|周会|邮件|回信|信件|感谢信|里程碑|项目(?:计划|规划|排期)|故事点|冲刺|迭代计划|"
    r"数据(?:分析|可视化|清洗|集)|技术文档|头脑风暴|代码审查|"
    r"\b(?:meetings?|minutes|emails?|business letters?|milestones?|project (?:plans?|roadmap)|"
    r"story points?|sprints?|data (?:analysis|analysts?|visuali[sz]ation)|datasets?|brainstorming|"
    r"(?:user|installation) (?:manual|guide)|technical documentation|code review)\b")
_WORDING = re.compile(
    r"造(?:一?个)?(?:.{0,8}例)?句|注音|怎么[念读]|[字词]的?本义|哪种说法|语序|口语里|偏旁|押韵|语法问题|"
    r"(?:几|每|[一二两三四五六七八九十\d])个字(?!段)|(?:空白|空格).{0,10}(?:去掉|去除|删除)|"
    r"(?:改|换|说|变|写得).{0,20}(?:委婉|客气|礼貌|俏皮|口语化|像.{0,6}请求)|"
    r"\b(?:in a sentence|read .{0,33}aloud|silent letters?|mnemonic|(?:plural|singular|pronunciation) of|"
    r"ipa for|pronounce|figure of speech|rhyming|between the words|way to say|sounds? (?:more|less)|"
    r"(?:slashes|underscores|dashes|hyphens).{0,25}spaces|(?:is or are|was or were))\b")
_CASUAL = re.compile(
    r"为什么|为何|多久|多少|谁|几[份天本个张桌号]|什么|哪[个位]|意思|关系|合适|奇怪|正常|自然|必要|适合|还是|"
    r"会不会|有没有|是不是|[吗呢呀么]\s*[?。!]*$|"
    r"\b(?:who|whose|which|why|where|meaning|mean|when|what time|how (?:many|long|much)|"
    r"is|was|are|were|do|does|did|am|should|would|can)\b")
_WORK = re.compile(
    r"行动项|截止|决议|决定|结论|负责人|待办|优先级|容量|分组|分布|平均|依赖|交付|工期|加权|图表|转写|"
    r"(?:可(?:以|否)|能|帮|替我|麻烦|需要|如何|怎么|是否|想).{0,9}(?:做|给|来|改|写|拟|整理|补|列|发|提取|归纳|汇总|分析|设计|准备|分配|评估|实现)|"
    r"(?:^|[,;:])\s*(?:请|顺便|先|再|替我|帮我|另外){0,3}(?:写|起草|拟|整理|设计|创建|实现|编写|核实|部署|对比|列|提供|生成)|"
    r"\b(?:sql|pandas|dataframe|chart|graph|transcript|action items?|decisions?|owners?|deadlines?|takeaways?|"
    r"capacity|dependencies|outliers?|missing|distribution|average|median|weighted|pull request|backlog|"
    r"(?:can|could|may) i (?:get|have)|(?:would|could|can|will) you|i(?:'d| would) like|"
    r"(?:is|would) it (?:be )?possible|any chance|what should .{0,40} be)\b")

_OFFICE_BREAK = re.compile(
    r"(?<=[。;!?\n])\s*|(?<=\w)\.\s+|,\s*(?=顺便|再请|另外|还有|也请|还要|同时|"
    r"(?:then|also|separately|and (?:can|could|would) you)\b)"
)
_COMMISSION = re.compile(
    r"\$[a-z]|(?:帮我|替我|麻烦你|请|我需要|按要求).{0,20}(?:编写|写|做|设计|制作|整理|准备|安排|搭建|分析|检查|审查|评估|给|列|核对|审核)|"
    r"^(?:写|做|起草|编写|整理|根据|撰写|制作|搭建|实现|开发|设计|给我|对比|翻译|帮我|建一个)|"
    r"\b(?:we|i) (?:would like|want|need|require)\b|"
    r"^(?:(?:please|first|also|next|then|separately|could you|can you|just|now|help me)\s+){0,4}"
    r"(?:write|prepare|draft|give|organize|create|make|summari[sz]e|produce|take|turn|put|assemble|build|design|extract|"
    r"draw|analy[sz]e|compare|review|fix|plan|implement|develop|inspect|track|schedule|check|set up|verify|audit)\b"
)
_WRITING_TASK = re.compile(
    r"^(?:(?:帮我|请|麻烦|替我|需要|我想|可以|能否|能不能|再|另外|先|给.{1,12})\s*){0,4}"
    r"(?:写|拟|起草|草拟|生成|制作|回复|整理|汇总).{0,25}(?:信|函|邮件|纪要|报告|手册|文档|计划)|"
    r"^(?:(?:please|can you|could you|would you|i need you to|now|also|then|help me|just) )*"
    r"(?:write|draft|prepare|compose|create|generate|produce|send|summari[sz]e)\b.{0,60}"
    r"\b(?:e-?mails?|letters?|meeting (?:notes|minutes)|reports?|manuals?|plans?)\b"
)
_FOLLOWUP_QUESTION = re.compile(
    r"还剩|相差|一共|加起来|总共|多少|几点|哪天|多久|周几|星期几|谁|几(?:分|秒|个|次|封|份|张|人)|"
    r"哪[位个]|指的是?|(?:这里|句子|文中)的.{1,5}指|你觉得|"
    r"\b(?:how much|how many|how long|what time|what day|which came first|where|why|who|whose|"
    r"was|were|would|do i|can i|should|am i|how can i|did|figure of speech)\b|odd one out"
)


def _incidental(part):
    """Question about a familiar term, as distinct from a commission using that term."""
    if (len(part) > 240 or "$" in part or _WRITING_TASK.search(part) or _BUILD.search(part) and _SYSTEM.search(part)
            or _CHECK_CLAIM.search(part)):
        return False
    if _WORDING.search(part) and (_TOPIC.search(part) or re.search(
        r"空白|空格|例句|注音|\b(?:way to say|plural of|singular of|ipa for)\b", part
    )):
        return True
    if re.search(r"请问.{0,15}的时候|做.{1,14}的人.{0,10}(?:吗|是不是)|"
                 r"(?:纸条|便签|标语|通知).{0,15}写着.{0,40}(?:有没有说|有没有提|提到|能否确定)|"
                 r"^do i need (?:permission|approval|consent) to\b", part) and "?" in part:
        return True
    if _COMMISSION.search(part):
        return False
    if re.search(r"\b(?:what (?:people|they) mean by|meaning of|what does .{0,50} mean)\b", part):
        return True
    question = "?" in part or re.search(r"为什么|为何|\bwhy\b|^(?:is|are|was|does|did|should) ", part)
    return bool(question and _TOPIC.search(part) and _CASUAL.search(part) and not _WORK.search(part))


def _office_focus(text):
    if not (_TOPIC.search(text) or _WORDING.search(text)):
        return text
    parts = [p for p in _OFFICE_BREAK.split(text, maxsplit=10) if p]
    kept = [p for p in parts if not _incidental(p)]
    # A short narrative and its comprehension question are one task.
    # A preceding commission or subsequent work item must survive.
    if (len(parts) > 1 and len(text) <= 450 and _FOLLOWUP_QUESTION.search(parts[-1])
            and ("?" in parts[-1] or _WORDING.search(parts[-1]) or "odd one out" in parts[-1])
            and not _TOPIC.search(parts[-1]) and all(not (_WORK.search(p) and not _WORDING.search(parts[-1])
                or _COMMISSION.search(p)
                or _BUILD.search(p) and _SYSTEM.search(p) or _CHECK_CLAIM.search(p)) for p in parts)):
        return ""
    return "; ".join(kept) if len(kept) != len(parts) else text


_MEDIUM = re.compile(
    r"(?:^|(?<=[,。;!?]))\s*(?:这(?:本|份|张)|在|给|为|已有的?){0,2}(?:双页|电子|电子版|双页电子|印刷版)?"
    r"(?:指南|手册|报告|投影片|幻灯片|邮件)(?:里|中|内)(?=要|想|让|展示|呈现|引用|对比|比较|的)"
)
_OTHER_GOAL = re.compile(
    r"数据可视化|四分位|数据分布|哪.{0,5}图|图表|箱线图|横轴|纵轴|计算|换算|进制|单位转换"
)
_MEASURE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:[毫厘千分]?米|公斤|千克|分钟|小时|元|页|张|件|份|(?:cm|mm|minutes?|inches|hours?)\b)"
)
_SOLVE = re.compile(
    r"多[少长宽高]|[几哪](?:[毫厘千分]?米|本|元|张|个|份|件|种)|合用的|只回.{0,6}号|至少|最多|"
    r"\b(?:how (?:many|much|wide|far|long|tall)|which (?:box|size|one)|what (?:size|length|width))\b"
)
_MEASURE_WORK = re.compile(
    r"\$[a-z]|写|设计|开发|请用|搭建|评估|实现|规划|编排|排期|起草|整理|生成|制作|做成|"
    r"分析.{0,15}(?:数据|明细|表格)|数据[集表].{0,18}(?:分析|统计)|"
    r"(?<![a-z])(?:sql|pandas|dataframe|excel|postgresql|sqlite)(?![a-z])|"
    r"\b(?:build|write|plan|design|implement|create|review|generate|draft|prepare|format|edit)\b"
)


_TASK_LABEL = re.compile(
    r"(?:^|(?<=[;。.!?\n]))\s*(?:"
    r"(?:a (?:separate|different)|another|the (?:next|other)) (?:project|client|team|group) "
    r"(?:(?:also )?(?:needs?|wants?|requires?) (?:this|the following)|has (?:another|a separate) task)|"
    r"[^,;。.!?\n:]{0,12}(?:团队|项目|小组|部门|客户)(?:另有|有|还有)(?:不同的|另一个|一个|一项)?"
    r"(?:任务|需求|请求)(?:,?\s*请?(?:另外|另行|独立|单独)处理)?"
    r")\s*:\s*"
)


_LABEL = re.compile(
    r"(?P<prefix>起名为|命名为|名字是|名叫|名为|取名叫|代号为|代号是|\b(?:named|called|codename[d]?) )"
    r"\s*[a-z][a-z0-9_]{0,35}(?:-[a-z0-9_]{1,35}){1,4}(?![a-z0-9_$-]|\.[a-z0-9])"
)
_FOLDER_LABEL = re.compile(
    r"(?<![a-z0-9._$-])[a-z][a-z0-9_]{0,35}(?:-[a-z0-9_]{1,35}){1,4}"
    r"(?=\s+(?:文件夹|文件名|folder\b|directory\b))"
)
_REPORTED_PLAN = re.compile(
    r"(?P<boundary>[,;。!?]|\.\s+)\s*(?:(?:有人|别人|同事|朋友|上次他们)(?:曾经|之前)?(?:建议|提议|打算|说要)|"
    r"(?:someone|they|a colleague|my coworker) (?:suggests?|suggested|proposed|recommended) )"
    r"[^,;。.!?\n$\x01]{2,100}(?=[,;。.!?]\s*(?:(?:请|要|帮我)?(?:判断|确定|是否|哪些|能否|应该)|"
    r"(?:is|should|which|what)\b))"
)


def _project_label(match):
    """Keep a requested tool name intact even when it looks like a project slug."""
    before = match.string[max(0, match.start() - 28):match.start()]
    after = match.string[match.end():match.end() + 20]
    if (re.search(r"(?:技能|工具|调用|使用|启用|加载|\b(?:skills?|tools?|invoke|call|use|run|load))\s*$", before)
            or re.match(r"\s*(?:的)?(?:技能|工具|skill\b|tool\b)", after)):
        return match[0]
    return match["prefix"] + "…"


def scope(masked):
    """Retract prior turns only at instruction boundaries, never an email's subject or purpose."""
    masked = _TASK_LABEL.sub(lambda m: "; " if m.start() else "", masked)
    masked = payload.scope(masked)
    # Chinese A-not-A questions ask whether to do the work. Preserve
    # genuine denials and leave every quoted argument unchanged.
    masked = re.sub(r"(?<!不)(?:需(?:要)?不需要|要不要|用不用)", "是否需要", masked)
    # A project label can resemble an action. Preserve explicit invocations.
    masked = _LABEL.sub(_project_label, masked)
    masked = _FOLDER_LABEL.sub("…", masked)
    masked = _REPORTED_PLAN.sub("", masked)
    if re.match(r"^(?:请|只|帮我|麻烦|仅需|把|将){0,5}(?:下面|以下|后面|接下来).{0,20}(?:复制|照抄|转发|复述)"
                r".{0,12}(?:不用|无需|不要|别).{0,8}(?:执行|操作|照做|去做)[。;\n]", masked):
        return ""
    masked = _ATTRIBUTION.sub("", masked)
    masked = _PREFACE.sub("", masked)
    masked = _BACKGROUND_LABEL.sub("", masked)
    masked = _TOPIC_LABEL.sub("", masked)
    if _OTHER_GOAL.search(masked):
        masked = _MEDIUM.sub("", masked)
    if _REPLY_FORMAT.search(masked) and not _REPLY_FORMAT.fullmatch(masked):
        masked = _REPLY_FORMAT.sub("", masked)
    masked = _CONTENT_DETAIL.sub("", masked)
    masked = _INCLUDED_LIST.sub(r"\1", masked)
    masked = _BOUND_COMMAND.sub(r"\1 ", masked)
    for match in reversed(list(_RETRACT.finditer(masked))):
        if not _WITHDRAWAL_PREFIX.search(masked, 0, match.start()):
            continue
        preceding = ""
        if _LAST.search(match[0]):
            prior = masked[:match.start()].strip(" ,.;。!?\n")
            boundaries = list(_UNIT.finditer(prior))
            if boundaries:
                preceding = prior[:boundaries[-1].start()]
        end = _RESUME.search(masked, match.end())
        following = masked[end.end():].strip() if end else ""
        masked = "; ".join(filter(None, [preceding, following]))
        break
    masked = _REPORTED.sub(lambda m: m[0].split("\u0001")[0] + "…", masked)
    masked = _SUBJECT.sub("", _ANSWER_USE.sub("", masked))
    if relations.self_contained(masked):
        return ""
    work = relations.primary(deliverables.primary_work(_office_focus(coordination.without_material(masked))))
    # Removing an inline acceptance clause can leave "finish . New work".
    # Restore the sentence boundary without joining file extensions or quoted data.
    return re.sub(r"(?<=[a-z0-9])[ \t]+(?=\.\s)", "", work)


def formatting_scope(query):
    """Disambiguate typography from a command to format the supplied text."""
    if "排版" not in query:
        return query
    # A design commission can specify typography. Exclude quoted and pasted
    # source material from the evidence for creating a visual deliverable.
    header = QUOTED.sub(" … ", query).partition(":")[0]
    if _VISUAL_WORK.search(header):
        return query.replace("排版", "…")
    # A project or recipient can also have a name that looks like a verb.
    # A later occurrence can still be an actual formatting request.
    return _FORMAT_MODIFIER.sub("…", query)


def list_exercise(text):
    """Deleting an item in a counting exercise is part of the example."""
    return bool(_ENUMERATION.search(text) and _LANGUAGE_OPERATION.search(text)
                and not re.search(r"写(?:一?个)?(?:插件|程序|脚本|函数).{0,10}(?:自动|用于|用来|实现)", text))


def language_job(query):
    quoted = QUOTED.sub(" … ", query)
    if _REPHRASE_COMMAND.search(quoted):
        return True
    statement = quoted.rstrip("。.!? ")
    if len(statement) <= 240 and _NUMERAL_CONVERSION.fullmatch(statement):
        return True
    if len(statement) <= 240 and _TERM_QUESTION.search(statement) and not VERIFY_COMMAND.search(statement):
        parts = (p.removeprefix("请问") for p in _OFFICE_BREAK.split(statement))
        if not any(_COMMISSION.search(p) or _WRITING_TASK.search(p) for p in parts):
            return True
    if re.match(r"^(?:what(?:'s| is)|give me|find) (?:an? |the )?"
                rf"{_LANGUAGE} "
                r"(?:translation|equivalent) (?:of|for) +…", quoted):
        return True
    if re.match(r"^(?:请|麻烦|帮我|只|仅|简单|简短|用一句话){0,5}(?:说说|解释|讲讲|说明).{2,60}"
                r"(?:和|跟|与).{2,60}(?:区别|差别|有什么不同)[。?!]?$", quoted):
        return True
    header = re.split(r"[:\n]", quoted, maxsplit=1)
    if len(header) == 2 and DATA_HEAD.search(header[0]):
        return True
    if list_exercise(quoted):
        return True
    if _SOLVE.search(quoted) and len(_MEASURE.findall(quoted)) >= 2 and not _MEASURE_WORK.search(quoted):
        return True
    if re.search(r"(?:^|[。;!?])\s*(?:请|帮我|替我|给|为){0,3}.{0,14}(?:编写|写|起草|制作|生成).{0,20}"
                 r"(?:用户手册|操作手册|技术文档|交接文档|产品说明书)|"
                 r"(?:审查|审阅|评审|审一下|走查).{0,18}(?:代码|补丁|仓库|改动|\b(?:diff|patch|pr|commit)\b)|"
                 r"^(?:please )?(?:audit|review|inspect)\b.{0,50}\b(?:crate|codebase|patch|pull request|commit)\b", quoted):
        return False
    if re.search(r"谁的(?:计划|想法|请求|愿望|发言|话|说法)|哪[个位](?:人|同学|同事).{0,12}(?:提到|要求|说过)", quoted):
        return True
    if _LANGUAGE_OBJECT.search(quoted) and re.search(
        r"(?:逗号|分号|顿号|空格|竖线|换行).{0,8}(?:连接|连起|隔开|分开|分隔|串起)", quoted
    ) and not _BUILD.search(quoted):
        return True
    if (_BUILD.search(quoted) and _SYSTEM.search(quoted) or _CHECK_CLAIM.search(quoted)
            or re.search(r"\bcopy[ -]?edit\b|审校全文|校订全文", quoted)):
        return False
    if ((_DURATION_ASK.search(quoted) and _DURATION.search(quoted)
            or _REORDER.search(quoted) or _DEFINITION.search(quoted))
            and not _SUBSTANTIVE.search(quoted)):
        return True
    if re.search(r"\b(?:crate|rust|python|golang|typescript|idiomatic|codebase)\b", quoted):
        quoted = re.sub(r"\bidioms?\b", "coding patterns", quoted)
    if _GRAMMAR.search(quoted) or _READING.search(quoted) or _ENCLOSING.search(quoted):
        return True
    if _LANGUAGE_OBJECT.search(quoted) and _LANGUAGE_OPERATION.search(quoted):
        return True
    if _SCENARIO.search(quoted) and _ARITHMETIC.search(quoted):
        return True
    if _IDENTIFIER_EDIT.search(quoted) and (
        _LANGUAGE_OBJECT.search(quoted) or re.search(r"\b(?:convert|rewrite|turn|change)\b", quoted)
    ):
        return True
    if query == quoted:
        return False
    # A quote in a domain request is commonly a label, example input or
    # subject. Response constraints like "only answer" do not change its goal.
    if re.search(
        r"(?:创建|新建|开发|编写|制作|打包)(?:一?[个份]|自己的)?(?:技能|skill).{0,120}(?:文件|配置|菜单|双语|示例|字段)|"
        r"\b(?:sql|dataframe|pandas)\b|用.{0,16}(?:做|创建|实现|开发|设计|搭建)|可用性测试|"
        r"冲刺规划|故事点|(?:api|接口)\s*文档|(?:做|设计|开发).{0,24}(?:原型|界面|网站)|"
        r"(?:接入|搭建|实现|部署|调试).{0,20}(?:mcp|api|接口|服务器)|"
        r"(?:想看|需要|交付).{0,40}(?:单文件|交互式?|可点击)(?:网页|网站|页面|html)?原型|"
        r"起草.{0,18}邮件|写.{0,8}(?:电子邮件|函|一封信)|(?:生成|撰写|整理).{0,8}(?:会议纪要|报告)|"
        r"\b(?:draft|compose|design|implement|write|create|build) (?:an? |the )?(?:e-?mail|report|plug-?in|skill|app)\b",
        quoted,
    ):
        return False
    # An unrelated quote in a later task cannot turn the opening paragraph
    # into a literal edit. Keep follow-up questions about the data in scope.
    start = quoted.find(" … ")
    previous = list(_UNIT.finditer(quoted, 0, start))
    offset = previous[-1].end() if previous else 0
    # A quoted filter or object name belongs to its sentence. Do not let
    # it turn an unrelated rendering request into an edit of that string.
    if re.search(r"(?:标(?:记)?为|名为|叫作?|标签为|\b(?:marked|tagged|named|labeled))\s*$", quoted[:start]):
        end = _UNIT.search(quoted, start + 3)
        if end and " … " not in quoted[end.end():]:
            quoted = quoted[:end.start()]
    has_prose = "“…”" in query or any(m[0][0] != "`" and not _NAME_OR_ID.fullmatch(m[0][1:-1])
                                     for m in QUOTED.finditer(query))
    return bool(_QUOTE_JOB.search(quoted, offset) or (has_prose and _QUOTE_REASONING.search(quoted, offset)))
