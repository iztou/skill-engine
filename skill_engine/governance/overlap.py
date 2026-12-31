"""Offline, evidence-first comparisons. Neither cosine nor a title authorizes removal."""
from collections import Counter
from contextlib import nullcontext
from itertools import combinations
import math
import re

from ..sections import body_of, split_guide
from .dependencies import _ACTIONS, _FILE

_WORD = re.compile(r"[a-zA-Z][\w+#-]*|[\u3400-\u9fff]+")
_STOP = set("""and are all any before can change code example file files for from guide guides have into must
quick start setup getting started overview new not only other out project read reference references run should skill skills step steps task tasks that
the their them then these they this use used user using what when where which with will you your""".split())
_MODAL = re.compile(r"\b(must not|do not|never|must|always|required to)\b|禁止|不得|必须|务必|始终", re.I)
_EXCEPTION = re.compile(r"\b(?:except|unless|if|only when)\b|除非|仅当|如果|例外", re.I)
_GENERIC = {"quick start", "usage", "example", "examples", "overview", "references",
            "instructions", "introduction", "workflow", "output format"}
_PRODUCT = re.compile(r"\b[A-Z][a-zA-Z0-9.+-]{2,}\b")
_BROAD = set("""cli api apis unit use test testing mock tests framework component components software
project github review audit implement documentation writing guide guidelines rules framework
deploy deployment install development when covers includes always triggers tools code create""".split())
_PRIVATE = re.compile(r"(?i)(?:token|secret|password|credential|api[-_]key|://|[a-z\d_-]{35})")


def _tokens(s):
    tokens = []
    for word in _WORD.findall(s.casefold()):
        if word[0].isascii():
            if word not in _STOP and len(word) >= 3:
                tokens.append(word)
        else:
            tokens.extend(word[i:i+2] for i in range(len(word)-1))
    return tokens


def _rules(text):
    """Identify explicit obligations in prose, never from fenced demonstrations."""
    fence = ""
    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.lstrip()
        if line.startswith(("```", "~~~")):
            if not fence:
                fence = line[:3]
            elif line.startswith(fence):
                fence = ""
            continue
        if fence or len(line) > 2000:
            continue
        for clause in re.split(r"(?<=[。！？.!?])\s*|[;；]", line):
            match = _MODAL.search(clause)
            if not match:
                continue
            phrase = clause[match.end():].strip(" :*`").casefold()
            exception = _EXCEPTION.search(phrase)
            core = phrase[:exception.start()] if exception else phrase
            key = re.sub(r"^(?:use|prefer|choose)\s+|^使用|^采用", "", core).strip(" ,，.。*`")
            key, *alternative = re.split(r"\s+(?:over|instead of)\s+", key, maxsplit=1)
            key = re.split(r"\s+(?:with|for)\s+", key)[0]
            if not 2 <= len(key) <= 72 or not _tokens(key):
                continue
            negative = match[0].casefold() in ("must not", "never", "do not", "禁止", "不得")
            conditional = bool(exception or _EXCEPTION.search(clause[:match.start()]))
            snippet = clause[match.start():].strip()[:112]
            if _PRIVATE.search(snippet):
                continue
            yield key, negative, conditional, line_no, snippet
            if alternative and not negative and 2 <= len(alternative[0]) <= 72:
                yield alternative[0], True, conditional, line_no, snippet


def _conflict(first, second):
    for target, neg, limited, line, first_rule in first:
        for other, opposite, scope, num, second_rule in second:
            if target != other:
                continue
            if neg != opposite or limited != scope:
                return (f"左侧第 {line} 行「{first_rule}」与右侧第 {num} 行「{second_rule}」"
                        "的要求方向或例外条件不同，需核实适用范围")
    return ""


def _profile(row):
    text = body_of(row["guide"]).strip()
    titles = {}
    for page in split_guide(text):
        if page.title.casefold() not in _GENERIC:
            titles.setdefault(page.title.casefold(), page.title)
    summary = row.get("description") or text[:280]
    prose = re.sub(r"(?m)^ {0,3}#{1,6}\s+.*$", "", text)
    words = _tokens(_FILE.sub("", prose))
    products = {w.casefold() for w in _PRODUCT.findall(summary)} - _BROAD - _STOP
    return dict(body=text, summary=summary, products=products, titles=titles,
                terms=set(_tokens(row.get("description") or prose[:280])),
                pairs=set(zip(words, words[1:])), words=set(words),
                rules=list(_rules(row["guide"]))[:64],
                extra=set(row["assets"])-{"SKILL.md"})


def _semantic(profiles, semantic):
    """Optional bounded batches. Neither raw guide text nor embeddings go to disk."""
    if semantic is None:
        return {}
    try:
        vectors = {}
        keys = list(profiles)
        for start in range(0, len(keys), 8):
            batch = keys[start:start+8]
            samples = [profiles[key]["summary"][:480] for key in batch]
            with getattr(semantic, "lock", nullcontext()):
                data = semantic._encode(samples)
            for key, vector in zip(batch, data, strict=True):
                values = tuple(map(float, vector))
                length = math.hypot(*values)
                if length and math.isfinite(length):
                    vectors[key] = tuple(v/length for v in values)
        return vectors
    except Exception:
        # A missing/cold model must not turn off lexical or dependency checks.
        return {}


def _ratio(common, left, right):
    return len(common) / max(1, len(left) + len(right) - len(common))


def _review(one, two, shared_roles, tools, linked, mutual):
    """Related entry points worth reviewing together, not a claim of equivalence."""
    reasons = []
    if mutual and any(re.search(r"\bdesign (?:guides?|rules|principles)\b|设计规范",
                                doc["summary"], re.I) for doc in (one, two)):
        reasons.append("互相引用，核查实现与规则入口，保留双向路径")
    if "计划执行" in shared_roles and linked:
        reasons.append("都负责执行已有计划，按执行方式分派，需保留被引用的辅助流程")
    if "部署" in shared_roles and tools:
        reasons.append("共用部署工具 " + "、".join(sorted(tools)[:2]) + "，区分默认操作与认证边界")
    shared_products = one["products"] & two["products"]
    if not shared_products:
        return reasons
    domain = "、".join(sorted(shared_products)[:3])
    terms = [doc["terms"] for doc in (one, two)]
    if "测试" in shared_roles and any(re.search(r"\btest(?:ing)? (?:and \w+ )?(?:framework|runner)\b|测试框架",
                                           doc["summary"], re.I) for doc in (one, two)):
        reasons.append(f"测试范围交叉于 {domain}，核对通用运行器和框架专用用例")
    separate_platform = bool(terms[0].intersection({"mobile", "desktop"})) != bool(
        terms[1].intersection({"mobile", "desktop"}))
    if not separate_platform and all(t.intersection({"component", "components"}) for t in terms) and (
            any(t.intersection({"interfaces", "architecture", "composition"}) for t in terms)
            and any(t.intersection({"performance", "optimization"}) for t in terms)):
        reasons.append(f"同属 {domain} 组件开发，区分接口设计与性能优化")
    return reasons


def _compare(a, b, one, two, deps, vectors, frequency, phrase_frequency):
    x, y = a["id"], b["id"]
    same_package = bool(a.get("hash") and a["hash"] == b.get("hash"))
    same_body = bool(one["body"] and one["body"] == two["body"])
    shared = one["words"] & two["words"]
    shared_title = one["titles"].keys() & two["titles"].keys()
    same_terms = one["terms"] & two["terms"]
    text_sim = _ratio(shared, one["words"], two["words"])
    topic_sim = _ratio(same_terms, one["terms"], two["terms"])
    common = one["pairs"] & two["pairs"]
    left = len(common) / max(1, len(one["pairs"]))
    right = len(common) / max(1, len(two["pairs"]))
    same_repo = bool(a.get("repo") and a["repo"] == b.get("repo"))
    conflict = _conflict(one["rules"], two["rules"])
    calls = a["name"] in deps[y]["required_by"], b["name"] in deps[x]["required_by"]
    dependent = any(calls)
    caps = [set(deps[i]["capabilities"]) for i in (x, y)]
    shared_roles = caps[0] & caps[1]
    roles = caps[0] | caps[1]
    distinct = {"审查", "实现"} <= roles and not (shared_roles & {"审查", "实现"})
    scopes = {"全仓范围", "变更范围"} <= roles and "审查" in shared_roles
    tools = [{d["target"].casefold() for d in deps[z]["requires"] if d["kind"] == "tool"}
             for z in (x, y)]
    reasons = _review(one, two, shared_roles, tools[0] & tools[1], dependent, all(calls))
    same_helpers = set()
    if same_repo and shared_roles.intersection(_ACTIONS):
        helpers = [{d["target"] for d in deps[z]["requires"]
                    if d["kind"] in ("script", "external") and "scripts/" in d["target"]}
                   for z in (x, y)]
        same_helpers = helpers[0] & helpers[1]
    meaningful = len(same_terms) >= 2 and (topic_sim >= .2 or same_repo and topic_sim >= .12)
    meaningful |= len(common) >= 3 and max(left, right) >= .20
    meaningful |= same_repo and (bool(same_helpers) or scopes and bool(same_terms))
    # Recover procedures described at very different lengths without treating
    # widely repeated boilerplate as a capability match.
    rare = [pair for pair in common if phrase_frequency[pair] <= 3] if same_terms and len(common) >= 10 else []
    procedure = len(rare) >= 10
    score = max(topic_sim, text_sim, min(left, right))
    cos = 0.
    if x in vectors and y in vectors:
        cos = min(1., sum(v*w for v, w in zip(vectors[x], vectors[y])))
    if not (same_package or same_body or dependent or conflict or reasons or meaningful or procedure or cos >= .80):
        return None

    evidence = []
    combination = False
    covers = None
    if same_package:
        kind, score = "duplicate", 1.
        evidence.append("完整技能目录指纹一致，仍需核对入口与部署策略")
    elif conflict:
        kind = "conflict"
        reasons.append("同一规则的方向或适用条件不同，请逐行复核")
        evidence.append(conflict)
    elif dependent or distinct:
        kind = "complement"
        if dependent:
            for u, v in ((a, b), (b, a)):
                for req in deps[u["id"]]["requires"]:
                    if req["kind"] == "skill" and req["target"] == v["name"]:
                        evidence.append(f'{u["name"]} 的 {req["evidence"]}，需保留调用链')
                        break
        else:
            evidence.append("一方偏实现，另一方偏审查，共享主题不能证明功能相同")
    elif same_body:
        kind, score = "overlap", 1.
        evidence.append("主指南正文相同，配套文件或触发条件未证实等价")
    else:
        kind = "complement" if reasons else "overlap"
        # Only report literal containment with enough context. Similar terms
        # and shared topic names alone do not establish directional coverage.
        for source, subject, obj, fraction in ((a, one, two, right), (b, two, one, left)):
            if (not reasons and fraction == 1 and len(common) >= 3 and not obj["extra"]
                    and obj["body"] in subject["body"] and subject["body"] != obj["body"]):
                covers = source["id"]
                kind = "covers"
                evidence.append(f'{source["name"]} 含对方完整正文，仍需核对触发范围')
                break
        if scopes:
            reasons.append("全仓审查和变更审查范围不同，可按范围分派")
        if same_helpers:
            reasons.append("同仓同类任务共享脚本引用，需分别保留参数与调用条件：" +
                           "、".join(sorted(same_helpers)[:2]))
        if one["extra"] != two["extra"]:
            evidence.append("配套文件不同，应保留两边资源")
        # A shared schema, rubric or boilerplate is not a shared task.
        common_action = shared_roles.intersection(_ACTIONS) - {"全仓范围", "变更范围"}
        same_task = common_action and len(common) >= 5 and min(left, right) >= .30
        combination = bool(meaningful and kind == "overlap" and (scopes or same_helpers or same_task))
        if combination and not reasons:
            reasons.append("任务和处理步骤均有交集，核实不同参数及触发条件")
        if combination and (deps[x]["protected"] or deps[y]["protected"]):
            evidence.append("存在指令或调用依赖，共用入口时仍须保留原有调用路径")
    if "查询" in shared_roles and len(common) >= 5 and max(left, right) >= .35:
        reasons.append("查询任务共享大段处理流程，核对问题范围和返回内容的差异")
    evidence.extend(reasons)
    if procedure:
        evidence.append(f"正文有 {len(rare)} 个在库中少见的共同词对，需对照具体操作和范围")
    if shared_title:
        evidence.append("共同章节：" + "、".join(sorted(shared_title)[:3]))
    if same_terms or shared:
        words = sorted(same_terms or shared, key=lambda w: (frequency[w], -len(w), w))
        evidence.append("共同用语：" + "、".join(w[:32] for w in words[:5]))
    if cos >= .80:
        evidence.append(f"简介语义相似度 {cos:.2f}，仅供候选召回")
    unique = {}
    for side, doc, other in (("left", one, two), ("right", two, one)):
        unique[side] = [title for key, title in doc["titles"].items() if key not in shared_title][:4]
        unique[side].extend(sorted(doc["extra"] - other["extra"])[:2])
    return dict(left=x, right=y, kind=kind, score=round(max(score, cos), 4), evidence=evidence,
                coverage=dict(left=round(left, 4), right=round(right, 4)), unique=unique,
                combination=combination, covers=covers, review_together=bool(reasons), review_reasons=reasons,
                shared_procedure=bool(procedure))


def analyze(rows, deps, *, semantic=None, warnings=None):
    """Coverage is the fraction of ordered word pairs shared by each guide."""
    usable = [row for row in rows if row["readable"] and row["guide"].strip()]
    profiles = {row["id"]: _profile(row) for row in usable}
    vectors = _semantic(profiles, semantic)
    if semantic is not None and len(vectors) != len(profiles) and warnings is not None:
        warnings.append("语义模型未能生成全部向量，已保留词法、规则与依赖比较。")
    frequency = Counter(term for p in profiles.values() for term in p["words"])
    phrase_frequency = Counter(pair for profile in profiles.values() for pair in profile["pairs"])
    results = []
    for a, b in combinations(usable, 2):
        result = _compare(a, b, profiles[a["id"]], profiles[b["id"]], deps, vectors, frequency, phrase_frequency)
        if result:
            if a.get("composition_role") or b.get("composition_role"):
                result["combination"] = False
                if a.get("composition_role") == b.get("composition_role") == "member" and result["kind"] == "overlap":
                    result.update(review_together=False, review_reasons=[])
                    result["evidence"].insert(0, "已通过 ponytail-quality 分派审查范围。")
            results.append(result)
    return sorted(results, key=lambda r: (-r["score"], r["left"], r["right"]))
