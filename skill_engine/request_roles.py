"""Resolve the object of an operation before ranking a fragment.

A fragment can have an explicit role, e.g. an instruction to review a
design. The words 'review' and 'comments' alone do not transfer that role
to code. These filters cannot add a name, choose a version or grant access.
"""
import re

_VISUAL = re.compile(
    r"视觉|用色|设计稿|样稿|标注稿|色板|设计师|设计系统|首屏|交互设计|配色|颜色|按钮状态|字重|字号|"
    r"\b(?:visual design|colou?r palette|design (?:review|system|mockup)|art direction)\b"
)
_CODE_REVIEW = re.compile(
    r"代码[评审]|审[阅查]代码|合并请求|提交记录|改动|补丁|评审人|审查者|采纳|反驳|"
    r"\b(?:patch|diff|code review|commit|pull request|reviewer|merge request)\b"
)
_PLUGIN_HOST = re.compile(r"千问|\b(?:qoder|qwen|workbuddy|zcode|deepseek|dsh)\b|plugin-creator")
_SKILL_LOOKUP = re.compile(
    r"有没有|能否找到|查找|找找|搜索|检索|可用清单|"
    r"\b(?:search|look (?:for|up)|find|discover|locate|available|already have|is there)\b"
)
_DATA_VIZ = re.compile(
    r"可视化|柱状图|折线图|绘制|做图|画一|选图|坐标轴|"
    r"\b(?:visuali[zs]e|charts?|data plots?|histogram|draw|plot|axes|dashboards?)\b"
)


def narrow(q: str, names: set[str]) -> set[str]:
    if not names:
        return names
    roles = set(names)
    if "receiving-code-review" in roles and _VISUAL.search(q) and not _CODE_REVIEW.search(q):
        roles.discard("receiving-code-review")
    if "receiving-code-review" in roles and _CODE_REVIEW.search(q) and re.search(
        r"反馈|意见|建议|\b(?:feedback|suggestions?|comments?)\b", q
    ) and not re.search(r"传言|事实核查|辟谣|\b(?:rumou?r|fact.check)\b", q):
        roles.discard("fact-checker")
    if "gpui-kit-design-guides" in roles and not re.search(r"网页|网站|web |html", q):
        roles.discard("web-design-guidelines")
    # Applying a package override is not a request to analyze a diff.
    if "understand-diff" in roles and re.search(
        r"patcheddependencies|pnpm-workspace|peerdependencyrules|"
        r"(?:依赖|第三方包).{0,14}补丁|补丁.{0,26}锁文件|\b(?:pnpm patch|patch (?:a |the )?dependency)\b", q
    ) and not re.search(r"影响|波及|变更范围|调用方|下游调用|git diff|\b(?:impact|affected|blast radius|callers?)\b", q):
        roles.discard("understand-diff")
    if "hatch-pet" in roles and not re.search(
        r"模型|服务状态|基准|排行|\b(?:llm|models?|benchmarks?|rankings?|uptime)\b", q
    ):
        roles.discard("modeldial")
    if "visualization-expert" in roles:
        if re.search(r"\b(?:seat(?:ing)?|ticket|map|keyboard) legend\b|座位图例|按键图例", q) and not _DATA_VIZ.search(q):
            roles.discard("visualization-expert")
        if re.search(r"(?:沿着|查看|图谱|调用).{0,24}路径|\b(?:path|route|edges?|nodes?) "
                     r"(?:through|in|along|on) (?:the |this |our )?(?:knowledge )?graph\b", q) and not _DATA_VIZ.search(q):
            roles.discard("visualization-expert")
        if "html-ppt-taste-editorial" in roles and re.search(
            r"静态预览|演示规范|幻灯片|预览稿|\b(?:static preview|slide deck)\b", q
        ) and not _DATA_VIZ.search(q):
            roles.discard("visualization-expert")
    if "digital-eguide" in roles and re.search(
        r"阿拉伯数字|\barabic (?:numbers?|numerals?|digits?)\b", q
    ) and not re.search(r"画册|导览|双页|跨页|手册|指南|\b(?:guides?|booklets?|spreads?|brochures?)\b", q):
        roles.discard("digital-eguide")

    if "plugin-creator" in roles:
        if "vite" in roles and re.search(
            r"vite[^,。;!?]{0,24}(?:插件|plug-?in)|(?:插件|plug-?in) (?:for|in) (?:a |the )?vite", q
        ) and not _PLUGIN_HOST.search(q):
            roles.discard("plugin-creator")
        if re.search(r"插件清单|插件目录|\bplugin (?:layout|manifest|directory)\b", q) and re.search(
            r"路径|目录|字段|命名|结构|\b(?:paths?|directories|fields?|names?|folder)\b", q
        ) and not re.search(r"(?:接入|实现|开发|配置|搭建).{0,14}mcp|"
                            r"\b(?:configure|connect|build|implement|develop) .{0,18}mcp\b", q):
            roles.discard("mcp-builder")
        if re.search(
            r"插件[, ]*(?:把|将|负责|自动|用于|用来|能|可以|让它).{0,36}(?:检查|校验|验证|验收)|"
            r"\bplug-?in (?:to|that|for|which) .{0,36}\b(?:checks?|verif\w+|validat\w+)\b", q
        ) and not re.search(r"另请|再请|另[做给写]|单独|\b(?:separately|independently)\b", q):
            roles.discard("verification-before-completion")

    if "manage-skills" in roles:
        if ("create-skill" in roles and re.search(r"技能.{0,12}(?:目录|示例|头部)|skill\.md", q)
                and not re.search(r"部署|禁用|分配|切换|\b(?:deploy|assign|disable|sync|install)\b", q)):
            roles.discard("manage-skills")
        elif re.search(r"场景|预设|\b(?:assign|apply|create|build|tag) .{0,18}\bpresets?\b", q) and not _SKILL_LOOKUP.search(q):
            roles.discard("skill-discovery")
    if "writing-skills" in roles and re.search(r"触发|技能.{0,24}测试|\b(?:retest|rerun|near misses|trigger tests)\b", q):
        roles.discard("verification-before-completion")
    return roles
