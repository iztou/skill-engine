"""Distinguish framework topics from examples, parameters and lifecycle details."""
import re


_NAME = r"pixi(?:\.?js)?(?:\s*v?8)?"
_PIXI = re.compile(r"(?<![a-z0-9])pixi(?:\.?js)?(?![a-z])")
_OVERVIEW = re.compile(
    rf"(?:框架|引擎|{_NAME})[ 的]*"
    r"(?:(?:总体|整体)(?:上|的)?(?:能|有|功能|用途|介绍)|全貌|概览|各大功能|主要模块|(?:提供|有)?哪些能力|能做些?什么)|"
    r"(?:框架|引擎|整个库).{0,10}各(?:个|大)?(?:模块|功能|部分).{0,14}(?:作用|解决|配合|负责)|"
    r"\b(?:(?:tour|introduction|overview) (?:to|of)|(?:main|major) (?:parts|features|capabilities) of) "
    rf"(?:the )?(?:library|engine|framework|{_NAME}(?=$|[.,;?!]| (?:and|library|engine|framework|as a whole)\b))|"
    rf"\bwhat (?:can {_NAME} do|is {_NAME} (?:mainly )?(?:used |good )?for)\b"
)
_SEPARATE = re.compile(
    r"另外|独立|另[请给写做]|再[给写做]|还要|[;；]|\b(?:separate(?:ly)?|also|then|in addition|"
    r"and (?:build|write|configure|create|implement|add|set up))\b"
)
_PIPELINE = re.compile(
    r"渲染(?:流程|管线|架构|管道|原理)|renderer\.render|"
    r"\b(?:render(?:ing|er)?|frame) (?:pipeline|architecture|lifecycle)\b|"
    r"\b(?:picks?|chooses?|selects?) (?:its|a|the) (?:renderer|backend)\b|"
    r"\b(?:render pipes?|draw submission|backend selection|frame through .{0,25}renderer)\b"
)
_TIMING = re.compile(
    r"帧回调|帧循环|时间步长|毫秒|刷新率|ticker|delta(?:ms|time)|\b(?:callback|time step|elapsed time)\b"
)
_RUNTIME = re.compile(
    r"无头|运行环境|浏览器外|离屏画布|适配器|dom\s*adapter|worker|headless|offscreen\s*canvas|"
    r"\bnode(?:\.js|js| (?:runtime|process|server|environment|adapter))|server.side|without (?:a )?(?:browser|dom)"
)


def vue_scope(query: str, found: set[str]) -> set[str]:
    """Exclude test harnesses before a narrower topic can hide Vue itself."""
    q, names = query.casefold(), set(found)
    if any(("-" in name and name in q) or "$" + name in q for name in names):
        return names

    # Mounting is part of route registration and view reuse, even outside tests.
    if (("vue-router-best-practices" in names and re.search(r"挂载|mount", q))
            or ("vue" in names and re.search(r"definemodel|defineemits|script setup|single.file component", q))
    ) and not re.search(
        r"测试|断言|桩|替身|测一下|\b(?:tests?|testing|vitest|specs?|mocks?|assert\w*|stubs?)\b|"
        r"wrapper\.|shallowmount|(?<![\w.])mount\(", q
    ):
        names.discard("vue-testing-best-practices")
    return names


def refine(query: str, found: set[str]) -> set[str]:
    """Refine a positive request before catalog and permission checks."""
    q, names = query.casefold(), set(found)
    if any(("-" in name and name in q) or "$" + name in q for name in names):
        return names
    if "vue-testing-best-practices" in names:
        names = vue_scope(q, names)
    if not _PIXI.search(q):
        return names

    # Require a project or version transition. A version alone is just context.
    if re.search(r"空目录|从零|\bempty (?:folder|directory)\b", q) and re.search(
        r"(?:建|搭|起).{0,28}(?:项目|工程)|\b(?:start|create|new|fresh|starter) .{0,30}project\b", q
    ):
        names.add("pixijs-create")
    if re.search(r"pixi(?:\.?js)?\s*(?:v(?:ersion)?\s*)?7(?!\d)", q) and re.search(
        r"(?:升到|升至|迁到|迁至|\b(?:to|for) )\s*(?:v(?:ersion)?\s*)?(?:8(?!\d)|第?八版)", q
    ):
        names.add("pixijs-migration-v8")
    if re.search(r"\bapplication\b", q) and re.search(r"auto[ -]?start|resize[ -]?to", q):
        names.add("pixijs-application")

    # A noninteractive project generator and an existing scene are distinct
    # objects. A seating chart can be the scene being profiled.
    if "pixijs-create" in names and re.search(r"无交互|非交互|无人值守|\bnon.interactive\b", q):
        names.discard("pixijs-events")
    if "pixijs-performance" in names and re.search(
        r"座位[图表]|座席图|\b(?:seat(?:ing)?|venue|stadium) (?:plan|chart|map)\b", q
    ) and not _SEPARATE.search(q):
        names.discard("visualization-expert")
    if re.search(r"九宫格|九切片|\b(?:nine|9)[ -]?(?:patch|slice)\b", q):
        names.add("pixijs-scene-sprite")
    # Overlay can denote either a DOM node or a compositing operation.
    if re.search(r"\b(?:multiply|lighten|darken|soft.light|hard.light|erase|color.burn|difference)\b", q) and re.search(
        r"\b(?:blend|overlay|composit\w*)\b", q
    ):
        names.add("pixijs-blend-modes")
        if not re.search(r"网页元素|输入框|\b(?:dom|html|css|textarea|input|div|iframe|domcontainer)\b", q):
            names.discard("pixijs-scene-dom-container")

    if "pixijs-core-concepts" in names or (_PIPELINE.search(q) and re.search(
        r"讲|解释|原理|怎么|如何|\b(?:explain|what|why|how|trace|walk|when|which)\b", q
    ) and not names & {"pixijs-performance", "pixijs-custom-rendering"}):
        names.add("pixijs-core-concepts")
        # 'Graphics backend' and 'draw command' refer to the renderer, not shapes.
        if not re.search(r"矢量|路径|描边|填充|画圆|\b(?:paths?|shapes?|stroke|fill|circles?|rectangles?)\b|"
                         r"\bgraphics\b(?! (?:backend|api|pipeline))", q):
            names.discard("pixijs-scene-graphics")

    if re.search(r"旋转中心|轴点|轴心|\bpivot\b", q) and re.search(
        r"容器|编组|子(?:项|节点)|层级|\b(?:container|group|children|reparent)\b", q
    ):
        names.add("pixijs-scene-container")
        if re.search(r"指针|\bpointer\b", q) and not re.search(
            r"事件|点击|鼠标|拖|触[摸控]|冒泡|捕获|命中|滚轮|监听|交互|pointer[a-z]+|"
            r"\b(?:capture|events?|drag\w*|click\w*|mouse|touch|wheel|motion|hit ?area)\b", q
        ):
            names.discard("pixijs-events")

    # A font atlas and update frequency can both be properties of one label.
    bitmap = re.search(r"位图(?:字|文)|bitmap[ -]?(?:text|font)", q)
    if bitmap:
        names.add("pixijs-scene-text")
        if re.search(r"(?:字形|字体)图集|(?:font|glyph) atlas", q) and not re.search(
            r"资源包|预载|预取|加载|卸载|\b(?:preload|load|unload|bundles?)\b", q
        ):
            names.discard("pixijs-assets")
    if (bitmap or "pixijs-scene-dom-container" in names) and re.search(
        r"每帧|帧更新|\b(?:each|every|per) frame\b", q
    ) and not _TIMING.search(q):
        names.discard("pixijs-ticker")

    # A display node and an offscreen object are not execution environments.
    if names & {"pixijs-scene-dom-container", "pixijs-performance"} and not _RUNTIME.search(q):
        if re.search(r"\bnodes?\b|off[ -]?screen", q):
            names.discard("pixijs-environments")

    # Preserve explicitly separate requests, including a tour plus an example to build.
    if _OVERVIEW.search(q):
        names.add("pixijs")
        if not _SEPARATE.search(q):
            names = {n for n in names if not n.startswith("pixijs-")}
    elif any(n.startswith("pixijs-") for n in names) and not _SEPARATE.search(q):
        names.discard("pixijs")
    return names
