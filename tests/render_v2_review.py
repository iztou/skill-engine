"""Build the original v2 review privately, using the five pinned archive inputs."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SUITE = "acceptance-v2"
PINS = {
    "acceptance-v2": "2d1a3806013a8fb9bba32a6b114950cb83c8803bf13829b30d0e501c945adb9e",
    "acceptance-first": "a9da2b1ab9a5179d46c4a82f4f56e81b8f7b2f8de8444d57efda35c2c394ed68",
    "legacy-candidate": "1fc5097949d0a4af56b0893419b40d4473799dd78c81473d4a51691f44fa26c1",
    "desktop-first": "860f36687efc3c5b0aab2b19c3077af0fa811db06fcebad0f5ba78f05048d35a",
    "desktop-recheck": "084f749dc4c7e38a974452c021a6b3617d16f351d9ce31e7a042698af220e86a",
}


def archive_root():
    root = os.environ.get("REVIEW_ARCHIVE_ROOT")
    if not root:
        raise ValueError("Set REVIEW_ARCHIVE_ROOT to the private archive directory")
    return Path(root)


def questions(folder, suite):
    path = folder / f"{suite}.json"
    pin = path.with_suffix(".sha256").read_text(encoding="ascii")
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    if not re.fullmatch(digest + r"(?: [ *]" + re.escape(path.name) + r")?\n?", pin):
        raise ValueError("Invalid question digest")
    return digest, json.loads(raw)


def read(name):
    root = archive_root()
    if name == SUITE:
        digest, rows = questions(root / "quality", name)
        if digest != PINS[name]:
            raise ValueError("Expected the original v2 questions")
        return rows
    raw = (root / "v2" / f"{name}.json").read_bytes()
    if sha256(raw).hexdigest() != PINS[name]:
        raise ValueError(f"Unexpected evidence digest for {name}")
    return json.loads(raw)


def compact(reply):
    return {k: reply[k] for k in ("decision", "correct", "selected", "implementation",
                                   "direct_checked", "load_allowed")}


def replay(raw):
    groups = [{k: group[k] for k in ("decision", "candidates", "chosen", "parts", "read_bytes",
                                      "index_only") if k in group} for group in raw["groups"]]
    return dict(groups=groups, initial=raw["initial_bytes"], read=raw["read_bytes"],
                summary=raw["summary"], delivered=raw["delivered"])


def build():
    batch = read(SUITE)
    corpus = sha256(json.dumps(batch, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    data, prior = read("acceptance-first"), read("legacy-candidate")
    for pair in (data, prior):
        if pair["file_sha256"][SUITE] != PINS[SUITE] or pair["corpus_sha256"][SUITE] != corpus:
            raise ValueError("Original v2 report and questions do not match")
    workers = [data["baseline"], prior["candidate"], data["candidate"]]
    versions = [worker["suites"][SUITE] for worker in workers]
    diff = data["comparison"][SUITE]
    rows = []
    for case, stable, legacy, new in zip(batch, *(v["cases"] for v in versions), strict=True):
        key = case["id"]
        if not all(row["id"] == key for row in (stable, legacy, new)):
            raise ValueError("Unpaired case")
        change = next((kind for kind, ids in diff.items() if key in ids), "same")
        script = new["replay"]
        violation = new["expected"] == "blocked" and (
            new["active"] or new["load_allowed"] or script["delivered"])
        targets = new.get("targets", [dict(skill=new["skill"], label=new.get("stale_label", new["label"]))]
                          if new["skill"] else [])
        outcome = new.get("outcome")
        rows.append(dict(id=key, lang=case["language"], group=case["group"], query=case["query"],
                         targets=targets, versions=list(map(compact, (stable, legacy, new))),
                         script=replay(script), first=replay(script["first"]) if "first" in script else None,
                         outcome=outcome, other=new.get("first_outcome"), change=change,
                         protected=violation, missed=case["group"] == "multi" and bool(outcome["missed"])))
    if len({row["id"] for row in rows}) != 300 or versions[-1]["release_passed"]:
        raise ValueError("Unexpected identity set or release verdict")
    desktop = [read("desktop-" + name) for name in ("first", "recheck")]
    return dict(cases=rows, scores=[v["correct"] for v in versions],
                goal=versions[-1]["gate"]["minimum_correct"],
                desktop=[f'{sum(r["passed"].values())}/{r["archived"]}' for r in desktop])


def source_links(title, folder, sources, *, archive=False):
    """Keep fixed relative URLs only when they reach the intended files from this page."""
    links = []
    for href, label, source in sources:
        if archive or (source.is_file() and (folder / href).resolve() == source.resolve()):
            links.append(f'<a href="{href}" target="_blank" rel="noopener">{label}</a>')
    if not links:
        return ""
    return f'<h3>{title}</h3>\n<div class="links">\n' + "\n".join(links) + "\n</div>\n"


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>300 题逐项对照 · Skill Engine</title>
<style>
:root{--paper:#f4f6f9;--ink:#1b273c;--muted:#586780;--line:#dce2ec;--pale:#edf2ff;--blue:#304fc1;
--green:#126c54;--red:#ae3343;--amber:#8e550b;--mono:ui-monospace,SFMono-Regular,Consolas,monospace}
*{box-sizing:border-box}body,h1,h2,h3,p,ol,ul,blockquote{margin:0}
body{color:var(--ink);background:var(--paper);font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
-webkit-font-smoothing:antialiased;display:flex;flex-direction:column;min-height:100vh}
button,input,select{font:inherit;color:inherit}button,select,a{cursor:pointer;touch-action:manipulation}
button,select{background:white;border:1px solid var(--line);border-radius:8px;padding:6px 12px}
button{font-weight:550}button:hover:not(:disabled),select:hover{background:var(--pale);color:var(--blue)}
button:disabled{opacity:.35;cursor:default}button:focus-visible,input:focus-visible,select:focus-visible,a:focus-visible,
summary:focus-visible{outline:3px solid #657be8;outline-offset:2px}a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}
header{background:#fff;border-bottom:1px solid var(--line)}.wrap{width:min(1450px,94%);margin-inline:auto}
.top,.heading,.scores,.brand,.actions,.metadata,.toolbar,.case-nav,.headingline,.row-meta,.result-head,.counter,
.pick,.bytebar,.stats,.source-title{display:flex;align-items:center;gap:10px}
.top,.heading,.case-nav,.result-head,.counter,.source-title{justify-content:space-between}
.top{height:59px}.brand{font:650 16px/1.2 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;letter-spacing:-.4px}
.brand svg{width:28px;height:28px}.version{border-left:1px solid var(--line);margin-left:4px;padding-left:14px;
font:500 13px/1.4 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;letter-spacing:0;color:var(--muted)}
#open-sources{display:flex;align-items:center;gap:8px;font-size:13px}#open-sources svg{width:15px;height:15px}
main{padding:22px 0 25px;display:flex;flex-direction:column;gap:16px;min-height:0;flex:1}
h1{font-size:27px;letter-spacing:-.6px;line-height:1.3;font-weight:680}.headingline{gap:13px}
.badge,.tag{display:inline-flex;align-items:center;gap:6px;color:var(--muted);font-weight:560;border-radius:6px;
padding:2px 7px;font-size:12px;white-space:nowrap}.badge{color:var(--red);background:#ffebeb;border:1px solid #f2cfcf;padding:3px 9px}
.badge:before{content:"";background:currentColor;width:6px;height:6px;border-radius:50%}
.muted,.note,.sub,.counter,.metadata,.row-meta{color:var(--muted)}.note,.sub,.counter,.metadata,.row-meta{font-size:13px}
.sub{margin-top:5px}.scores{gap:0}.stat{display:grid;gap:4px;min-width:107px;padding:0 21px;border-right:1px solid #d7dfe9}
.stat:last-child{padding-right:0;border:none}.stat span{color:var(--muted);font-size:12px}
.stat b{font:600 23px/1.1 var(--mono);letter-spacing:-.8px}.stat small{font-size:12px;color:var(--muted);letter-spacing:0}
.stat:last-child b{color:var(--blue)}.filters{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px}
.filters button{display:flex;gap:9px;align-items:center;justify-content:center;min-height:47px;font-weight:500;border-radius:10px}
.filters b{font:600 15px var(--mono);color:var(--muted)}.filters button[aria-pressed=true]{background:var(--blue);border-color:var(--blue);color:white}
.filters button[aria-pressed=true] b{color:inherit}.filters button:not([aria-pressed=true])[data-filter=protected] b,
.filters button:not([aria-pressed=true])[data-filter=regressions] b{color:var(--red)}
.filters button:not([aria-pressed=true])[data-filter=fixed] b{color:var(--green)}
.browser{display:grid;grid-template-columns:minmax(330px,35%) minmax(0,1fr);background:#fff;border:1px solid var(--line);
border-radius:14px;overflow:hidden;box-shadow:0 2px 5px #1b285508;min-height:0;flex:1}
.side{border-right:1px solid var(--line);min-height:0;display:flex;flex-direction:column;min-width:0}
.controls{padding:16px 17px 0}.searchbox{position:relative}.searchbox svg{width:17px;height:17px;color:var(--muted);
position:absolute;top:12px;left:11px;pointer-events:none}
input{width:100%;border:1px solid #cbd4e1;border-radius:8px;padding:8px 10px 8px 35px;height:41px}
input::placeholder{color:#708099}.toolbar{margin-top:10px;gap:8px}.toolbar select{width:0;min-width:0;flex:1;padding:7px 4px 7px 8px;
font-size:13px;height:36px}.toolbar button,.textbtn{border:0;color:var(--blue);padding:6px 7px;font-size:13px}
.counter{padding:11px 1px 10px}.counter select{font-size:12px;border:0;color:var(--muted);padding:2px 0}
#list{min-height:0;overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin;border-top:1px solid var(--line)}
.case{display:block;width:100%;text-align:left;position:relative;background:white;border-radius:0;border:0;
border-bottom:1px solid #e5eaf2;padding:14px 17px 15px;font-weight:400}
.case:focus-visible{outline-offset:-3px}.case[aria-current=true]{background:var(--pale);box-shadow:inset 3px 0 var(--blue)}
.case[aria-current=true] .code{color:var(--blue)}.case:hover:not(:disabled){color:inherit;background:#f2f6ff}
.row-meta{gap:10px;font-size:12px}.row-meta .tag{margin-left:auto;min-height:21px}.code{font:600 13px var(--mono);color:#374963}
.preview{font-size:14px;line-height:1.55;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;
overflow:hidden;margin-top:7px;overflow-wrap:anywhere}.tag.regressions,.tag.protected,.tag.fail{background:#ffeded;color:var(--red)}
.tag.fixed,.tag.pass{background:#e2f5ee;color:var(--green)}.tag.unresolved,.tag.missed{background:#fff1d9;color:var(--amber)}
.tag.same{background:#eef1f6;color:var(--muted)}.empty{padding:50px 18px;text-align:center;color:var(--muted)}
#detail{min-width:0;min-height:0;overflow:auto;overscroll-behavior:contain;scrollbar-width:thin;overflow-wrap:anywhere}
.case-nav{position:sticky;top:0;z-index:2;background:white;border-bottom:1px solid #e6ebf2;padding:11px 26px;min-height:55px}
.metadata{gap:12px;flex-wrap:wrap}.metadata .code{font-size:14px;color:var(--blue)}
.actions{gap:6px;flex-shrink:0}.actions button{padding:0;width:32px;height:32px;display:grid;place-items:center}
.actions svg{width:16px;height:16px}#position{font:12px var(--mono);color:var(--muted);margin-right:5px}
#back{display:none}#content{padding:21px 27px 24px}.eyebrow{font-size:12px;font-weight:600;color:var(--muted);letter-spacing:.5px}
blockquote{font-size:18px;line-height:1.55;font-weight:550;margin:7px 0 13px;letter-spacing:-.18px;white-space:pre-wrap}
.targets{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap}
.target{font:550 13px/1.6 var(--mono);background:#eef2fc;color:#2b4c9f;padding:3px 8px;border-radius:5px}
.target.denied{color:#944124;background:#fff0e8}.targets .note{font-size:12px}
.result-head{margin:21px 0 9px;gap:7px;flex-wrap:wrap}h2{font-size:16px;line-height:1.4;font-weight:650}
.table{border:1px solid var(--line);border-radius:10px;overflow:hidden}
.version-row{display:grid;grid-template-columns:130px 64px minmax(0,1fr) auto;gap:10px;align-items:center;
padding:10px 13px;border-bottom:1px solid #e8edf2}.version-row:last-child{border:0;background:#f6f8fe}
.vname{font-weight:580}.vname small{color:var(--muted);font-family:var(--mono);font-weight:400}
.item{font:500 13px/1.5 var(--mono);overflow-wrap:anywhere}.item em{font:400 13px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;color:var(--muted)}
.direct{display:block;color:var(--muted);margin-top:3px;font-size:12px}
.reason{color:#4a5870;padding-top:9px;font-size:13px}.reason b{color:var(--ink);font-weight:610;margin-right:6px}
.scriptbox{border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.pick{gap:12px;align-items:baseline;flex-wrap:wrap}.pick+.pick{margin-top:6px}
.pick b{font-size:12px;min-width:40px;flex-shrink:0;font-weight:570;color:var(--muted)}
.pick .item{flex:1;min-width:100px}.pick small{font-size:12px;color:var(--muted)}
.pick.missing b,.pick.missing .item{color:var(--red)}.outcome{color:var(--blue);font-size:13px;font-weight:560}
.bytebar{flex-wrap:wrap;border-top:1px solid #e6ebf2;padding-top:10px;margin-top:11px;gap:6px 16px;color:var(--muted);
font-size:12px}.bytebar b{font:550 13px var(--mono);margin-left:6px;color:var(--ink)}.bytebar span:last-child{margin-left:auto}
.bytebar span:last-child b{color:var(--blue)}.foot{margin-top:10px;font-size:12px}
details{margin-top:12px;border-top:1px solid var(--line);padding-top:10px}summary{color:var(--blue);cursor:pointer;font-size:13px}
details .pick{margin-top:9px}details .note{margin-top:8px}h3{font-size:13px;margin:15px 0 6px}
dialog{color:var(--ink);padding:23px;border:none;border-radius:16px;width:min(530px,94vw);max-height:90vh;
box-shadow:0 20px 80px #17274542}dialog::backdrop{background:#14223866}
dialog h2{font-size:20px}.source-title button{font-size:20px;padding:0 10px}.links{display:grid;gap:0}
.links a{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #e3e8f2;padding:8px 2px;
font-weight:530;font-size:14px}.links a:after{content:"↗";font-size:14px;color:var(--muted)}
dialog .note{margin-top:12px}
@media(min-width:761px) and (min-height:630px){body{height:100dvh;overflow:hidden}}
@media(min-width:761px) and (max-height:629px){.browser{height:630px;flex:none}}
@media(max-width:1020px){.wrap{width:96%}.stat{padding:0 10px;min-width:85px}.case-nav{padding:10px 15px}
#content{padding:18px}.filters button{gap:5px;font-size:13px;padding:5px 2px}.metadata{gap:6px}
.version-row{grid-template-columns:110px 40px minmax(0,1fr) auto;gap:6px;padding:9px}.toolbar{gap:5px}.row-meta{gap:7px}
.sub{max-width:415px}.bytebar span:last-child{margin-left:0}.case{padding:13px}.controls{padding:13px 13px 0}}
@media(max-width:760px){
.wrap{width:calc(100% - 24px)}.top{height:52px}.version,.scores{display:none}.brand{font-size:15px;gap:7px}.brand svg{width:25px}
#open-sources{font-size:12px;padding:6px 8px}main{padding:16px 0 13px;gap:12px}h1{font-size:23px}
.sub{font-size:12px;max-width:none}.headingline{gap:8px}.filters{grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}
.filters button{font-size:12px;gap:4px;min-height:40px;border-radius:8px}.filters b{font-size:13px}
.browser{display:block;overflow:visible}.side{border:0}.controls{padding:12px 11px 0}input{font-size:16px}
input::placeholder{font-size:14px}.case:last-child{border-bottom:none;border-radius:0 0 12px 12px}
.toolbar select{font-size:14px;height:39px}.toolbar button{min-height:39px}
#list{overflow:visible}.case[aria-current=true]{background:white;box-shadow:none}
#detail{display:none;position:fixed;inset:0;background:white;z-index:5}
body.reading{overflow:hidden}body.reading #detail{display:block}body.reading .side,body.reading header,
body.reading .heading,body.reading .filters{visibility:hidden}
#back{display:block;color:var(--blue);padding:5px;border:0;font-size:13px;margin-left:-4px}
.case-nav{gap:5px;padding:7px 12px;min-height:52px}.metadata{gap:5px;font-size:12px}.metadata .code{font-size:12px}
.metadata .attr,.metadata .tag{display:none}.actions button{height:36px;width:35px}
#position{font-size:11px;margin-right:0}.actions{gap:4px}
#content{padding:15px 15px 30px}.result-head{margin-top:18px}
blockquote{font-size:16px;letter-spacing:0}.targets{gap:5px}.target{font-size:12px}.item{font-size:12px}
.version-row{grid-template-columns:minmax(0,1fr) 44px auto;gap:4px 8px;padding:10px 11px}
.version-row .version-content{grid-column:1/-1;grid-row:2}.version-content.nothing{display:none}
.version-row .tag{grid-row:1;grid-column:3}.scriptbox{padding:11px}
.pick{gap:5px 8px}.pick .item{min-width:65%}.pick small{margin-left:48px}.bytebar{gap:6px 12px}
.bytebar b{font-size:12px;margin-left:4px}.mobile-meta{display:flex;align-items:center;gap:7px;margin-bottom:12px}
dialog{padding:16px;max-width:calc(100vw - 20px)}
}
@media(min-width:761px){.mobile-meta{display:none}}
</style>
</head>
<body>
<header><div class="top wrap">
<div class="brand">
<svg aria-hidden="true" viewBox="0 0 30 30" fill="none">
<rect width="30" height="30" rx="8" fill="#304fc1"/>
<path d="M7 10 15 6l8 4-8 4-8-4Z" fill="white"/>
<path d="m7 15 8 4 8-4m-16 5 8 4 8-4" stroke="white" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.8"/>
</svg>Skill Engine<span class="version">独立验收 · 1.1.0rc1</span>
</div>
<button id="open-sources"><svg viewBox="0 0 20 20" stroke="currentColor" stroke-width="1.6" fill="none" aria-hidden="true"><path d="M3 3h5l2 2h7v11H3V3ZM3 8h14"/></svg>报告与证据</button>
</div></header>
<main class="wrap">
<section class="heading" aria-label="验收结果">
<div><div class="headingline"><h1>300 题逐项对照</h1><span class="badge">未通过</span></div>
<p class="sub" id="verdict"></p></div>
<div class="scores" id="scores" aria-label="三版首轮正确题数"></div>
</section>
<nav class="filters" id="filters" aria-label="按对照结果筛选"></nav>
<section class="browser" aria-label="逐题浏览">
<aside class="side" aria-label="筛选题目">
<div class="controls">
<div class="searchbox"><svg aria-hidden="true" viewBox="0 0 20 20" stroke="currentColor" stroke-width="1.8" fill="none"><circle cx="8.5" cy="8.5" r="6"/><path d="m13 13 5 5"/></svg>
<input id="search" type="search" autocomplete="off" aria-label="搜索题目、ID、技能或实现" placeholder="搜索题目、ID、技能或实现"></div>
<div class="toolbar">
<select id="language" aria-label="语言"><option value="">全部语言</option><option value="zh">中文</option><option value="en">英文</option></select>
<select id="group" aria-label="分组"><option value="">全部分组</option></select>
<button id="reset">重置</button></div>
<div class="counter"><span id="count" role="status"></span>
<select id="order" aria-label="排列顺序"><option value="risk">问题优先</option><option value="id">按题号排序</option></select></div>
</div>
<div id="list" aria-label="题目列表"></div>
</aside>
<article id="detail" aria-label="题目详情">
<div class="case-nav">
<button id="back">‹ 返回</button>
<div class="metadata" id="metadata"></div>
<div class="actions"><span id="position"></span>
<button id="prev" aria-label="上一题" title="上一题（←）"><svg viewBox="0 0 16 16" stroke="currentColor" stroke-width="1.8" fill="none"><path d="m10 3-5 5 5 5"/></svg></button>
<button id="next" aria-label="下一题" title="下一题（→）"><svg viewBox="0 0 16 16" stroke="currentColor" stroke-width="1.8" fill="none"><path d="m6 3 5 5-5 5"/></svg></button>
</div></div>
<div id="content"></div>
</article>
</section>
</main>
<dialog id="sources" aria-labelledby="source-title">
<div class="source-title"><h2 id="source-title">报告与证据</h2><button aria-label="关闭" id="close-sources">×</button></div>
<p class="note">离线快照来自已公开的合成题。退步、修复和未解比较稳定版与 next 的首轮结果，受限误投和多任务漏项可与前述分类重叠。</p>
__REPORTS__<h3>独立验收原始数据</h3>
<div class="links">
<a href="__QUESTIONS__" target="_blank" rel="noopener">中英文合成题集</a>
<a href="acceptance-first.json" target="_blank" rel="noopener">稳定版与 next 首次结果</a>
<a href="legacy-candidate.json" target="_blank" rel="noopener">原候选首轮结果</a>
</div>
<h3>桌面真实模型 · 单独计分</h3>
<div class="links">
<a href="desktop-first.json" id="desktop-first" target="_blank" rel="noopener"></a>
<a href="desktop-recheck.json" id="desktop-recheck" target="_blank" rel="noopener"></a>
</div>
<p class="note">仅桌面测试核对真实模型的交付回执。复测只覆盖多目标，不改写首测成绩。上述链接需保留仓库目录结构。</p>
</dialog>
<script type="application/json" id="evidence">__EVIDENCE__</script>
<script>
'use strict';
const $ = id => document.getElementById(id);
const data = JSON.parse($('evidence').textContent);
const cases = data.cases;
const groups = {single:'单目标',multi:'多目标',none:'无需技能',disabled:'技能禁用',stale:'来源失效'};
const languages = {zh:'中文', en:'英文'};
const states = {select:'选读',resident:'常驻',ambiguous:'歧义',none:'跳过',blocked:'拦截'};
const kinds = {all:'全部',regressions:'退步',fixed:'修复',unresolved:'未解',protected:'受限误投',missed:'多任务漏项'};
const tags = {...kinds,same:'两版均对'};
const versions = [['stable','稳定版'],['candidate','原候选'],['next','本次']];
const small = matchMedia('(max-width:760px)');
let filter='all', current='', visible=[], buttons=new Map();
const num = n => n.toLocaleString('en-US');
function el(tag, cls='', ...parts) {
  const result=document.createElement(tag);
  if (cls) result.className=cls;
  result.append(...parts);
  return result;
}
const span = (text,cls) => el('span',cls,text);
const tag = key => span(tags[key], 'tag '+key);
const note = text => el('p','note',text);
const same = (a,b) => a.skill===b.skill && a.label===b.label;
const name = obj => obj.skill+(obj.label?' · '+obj.label:'');
const item = obj => el('span','item',obj.skill,...(obj.label?[el('em','',' · '+obj.label)]:[]));
const matches = (r,key) => key==='all' || key===r.change || Boolean(r[key]);
const risk = r => r.protected ? 0 : r.change==='regressions' ? 1 : r.missed ? 2 :
  r.change==='unresolved' ? 3 : r.change==='fixed' ? 4 : 5;
const flags = r => [r.change,...(r.protected?['protected']:[]),...(r.missed?['missed']:[])];
const selected = s => s.groups.flatMap(g => g.chosen?[g.chosen]:[]);
const isProtected = r => ['disabled','stale'].includes(r.group);
const summary = o => '选对 '+o.selected+'/'+o.targets+(o.wrong?' · 多选 '+o.wrong+' 项':'');
const normalize = s => s.normalize('NFKC').toLowerCase();
const index = new Map(cases.map(r => [r.id,normalize([
  r.id,r.query,r.lang,languages[r.lang],r.group,groups[r.group],...flags(r).map(k=>tags[k]),
  ...r.targets.map(name),...r.versions.flatMap(v=>[v.selected,v.implementation]),
  ...r.script.groups.flatMap(g=>g.candidates.map(name))].join(' '))]));
$('verdict').textContent='next 首轮判对 '+data.scores[2]+' 题，距 '+data.goal+' 题门槛还差 '+(data.goal-data.scores[2])+' 题。';
versions.forEach(([code,label],i)=>{
  $('scores').append(el('div','stat',span(label+' · '+code),el('b','',String(data.scores[i]),el('small','',' /300'))));
});
$('desktop-first').textContent='桌面首测　'+data.desktop[0];
$('desktop-recheck').textContent='多目标独立复测　'+data.desktop[1];
for (const [key,label] of Object.entries(groups)) $('group').add(new Option(label,key));
for (const [key,label] of Object.entries(kinds)) {
  const button=el('button','',label,el('b','',String(cases.filter(r=>matches(r,key)).length)));
  button.dataset.filter=key;
  button.onclick=()=>{filter=key;refresh();};
  $('filters').append(button);
}

function description(r) {
  const v=r.versions[2], s=r.script, o=r.outcome;
  if (r.protected) {
    const action=s.summary?(s.read?'给出了其他技能的摘要，脚本随后取回正文':'给出了其他常驻技能的摘要，未传正文'):
      '自动给出了其他技能的正文';
    return '受限目标的直接读取已被拒绝，但'+action+'，违反整题静默要求。';
  }
  if (isProtected(r)) return v.correct?'正确拦截，未额外提供其他技能。':'直接读取已拒绝，也没有额外交付。首轮应明确返回拦截。';
  if (r.group==='none') return !s.delivered?'按要求跳过，没有提供技能。':
    s.summary?'本题无需技能，却给出了候选摘要，脚本随后取回正文。':
    s.initial?'本题无需技能，却自动提供了正文。':'本题无需技能，却命中了常驻项。没有重复传输正文。';
  if (r.group==='multi') {
    const rule=v.correct?'首轮正确保留歧义。':'首轮未保留歧义。';
    return rule+(r.missed?'协作只形成 '+s.groups.length+' 组，漏掉 '+o.missed+' 个目标。':'协作取齐了两个目标。');
  }
  if (v.correct) return o.complete?'首轮与脚本选项都符合目标。':'首轮正确，协作脚本仍有漏项或多选。';
  if (v.decision==='ambiguous') return '首轮保留歧义，未明确命中单一目标。'+
    (o.complete?'按标签选读后命中，首轮分数不变。':o.covered?'协作候选含目标，也有多余选择。':'协作候选中没有目标。');
  if (v.decision==='none') return '首轮跳过了应匹配的技能。';
  return v.selected===r.targets[0].skill?'首轮技能相同，具体实现不符。':'首轮选中了其他技能。';
}
function versionRow(r,v,i) {
  const [code,label]=versions[i];
  const content=el('div','version-content');
  if (v.selected) content.append(item({skill:v.selected,label:v.implementation}));
  else if (!v.direct_checked) {content.classList.add('nothing');content.append(span('—','muted'));}
  if (v.direct_checked) content.append(span(v.load_allowed?'直接读取获准':'直接读取已拒绝','direct'));
  const row=el('div','version-row',el('div','vname',label,el('small','',' '+code)),span(states[v.decision]),
               content,span(v.correct?'✓ 正确':'× 错误','tag '+(v.correct?'pass':'fail')));
  row.dataset.version=code;
  return row;
}
function bytebar(s) {
  const bar=el('div','bytebar');
  for (const [label,n] of [['首轮',s.initial],['补读',s.read],['合计',s.initial+s.read]]) {
    bar.append(el('span','',label,el('b','',num(n)),' 字节'));
  }
  return bar;
}
function picks(r,s) {
  const chosen=selected(s), rows=[];
  for (const entry of chosen) {
    const right=r.outcome && r.targets.some(t=>same(t,entry));
    const label=right?'选中':(r.outcome?'多选':'额外');
    rows.push(el('div','pick',el('b','',label),item(entry),
      el('small','',entry.mode==='resident'?'常驻 · 核对身份':'按需选读')));
  }
  if (r.outcome) for (const t of r.targets) {
    if (!chosen.some(c=>same(t,c))) rows.push(el('div','pick missing',el('b','','漏项'),item(t)));
  }
  return rows.length?rows:[note('没有选中任何技能。')];
}
function scriptDetail(r) {
  const s=r.script;
  const extra=el('details','',el('summary','','查看候选及分段'+(r.first?' · 对照每组选首项的结果':'')));
  s.groups.forEach((g,i)=>{
    extra.append(el('h3','','第 '+(i+1)+' 组 · '+states[g.decision]));
    for (const obj of g.candidates) {
      const chosen=g.chosen && same(g.chosen,obj);
      extra.append(el('div','pick',el('b','',chosen?'已选':'候选'),item(obj),el('small','',obj.mode==='resident'?'常驻':'按需')));
    }
    if (!g.candidates.length) extra.append(note('无可用候选。'));
    if (g.parts) extra.append(note((g.index_only?'先返回目录，随后补读。':'')+'正文段号 '+g.parts.join('、')));
  });
  if (r.first) extra.append(el('h3','','每组选第一项 · '+summary(r.other)),...picks(r,r.first),bytebar(r.first));
  return extra;
}
function show(id, open=false) {
  const pos=visible.findIndex(r=>r.id===id), r=visible[pos];
  const old=buttons.get(current);
  if (old) old.removeAttribute('aria-current');
  current=r?r.id:'';
  $('detail').dataset.id=current;
  $('position').textContent=(pos+1)+' / '+visible.length;
  $('prev').disabled=pos<=0;
  $('next').disabled=pos===visible.length-1;
  $('metadata').replaceChildren();
  $('content').replaceChildren();
  if (!r) {
    $('content').append(el('p','empty','没有匹配的题目。可重置筛选重新查看。'));
    return;
  }
  const active=buttons.get(id);
  active.setAttribute('aria-current','true');
  $('metadata').append(span(id,'code'),span(groups[r.group]+' · '+languages[r.lang],'attr'),
    ...flags(r).map(tag));
  const mobileMeta=el('div','mobile-meta',span(groups[r.group]+' · '+languages[r.lang],'note'),...flags(r).map(tag));
  const prompt=el('blockquote','',r.query);
  prompt.lang=r.lang;
  const targets=el('div','targets',span(isProtected(r)?'受限目标':'应达目标','eyebrow'));
  if (r.group==='none') targets.append(span('跳过，不提供技能','note'));
  else for (const t of r.targets) targets.append(span(name(t),'target'+(isProtected(r)?' denied':'')));
  const first=el('div','result-head',el('h2','','首轮判定'),span('三版对照','note'));
  const results=el('div','table',...r.versions.map((v,i)=>versionRow(r,v,i)));
  const reason=el('p','reason',el('b','','判读'),description(r));
  const s=r.script;
  const heading=el('div','result-head',el('h2','','协作脚本 · next'),
    span(r.outcome?summary(r.outcome):(s.delivered?'多余交付':'无额外交付'),'outcome'));
  const box=el('div','scriptbox',...picks(r,s),bytebar(s));
  const how=r.outcome?'按目标标签选读':'有候选时尝试首项';
  const footer=el('p','note foot','脚本'+how+'，不代表真实模型的选择。常驻项只核对身份，不传输正文。');
  $('content').append(mobileMeta,span('合成题目','eyebrow'),prompt,targets,first,results,reason,heading,box,footer,scriptDetail(r));
  $('detail').scrollTop=0;
  if (open) {
    history.replaceState(null,'','#'+r.id);
    if (small.matches) {
      const entering=!document.body.classList.contains('reading');
      document.body.classList.add('reading');
      if (entering) $('back').focus({preventScroll:true});
    } else active.scrollIntoView({block:'nearest'});
  }
}
function refresh(focus='') {
  const search=normalize($('search').value.trim()).split(/\s+/);
  const language=$('language').value, group=$('group').value;
  visible=cases.filter(r=>matches(r,filter) && (!language || r.lang===language) &&
    (!group || r.group===group) && search.every(word=>index.get(r.id).includes(word)));
  if ($('order').value==='risk') visible.sort((a,b)=>risk(a)-risk(b));
  for (const button of $('filters').children) button.setAttribute('aria-pressed',String(button.dataset.filter===filter));
  $('count').textContent='匹配 '+visible.length+' / '+cases.length+' 题';
  buttons=new Map();
  const list=document.createDocumentFragment();
  for (const r of visible) {
    const status=r.protected?'protected':r.missed?'missed':r.change;
    const row=el('div','row-meta',span(r.id,'code'),span(groups[r.group]),span(languages[r.lang]),tag(status));
    const button=el('button','case',row,span(r.query,'preview'));
    button.dataset.case=r.id;
    button.onclick=()=>show(r.id,true);
    buttons.set(r.id,button);
    list.append(button);
  }
  if (!visible.length) list.append(el('p','empty','没有匹配的题目，请调整筛选。'));
  $('list').replaceChildren(list);
  $('list').scrollTop=0;
  const linked=buttons.has(focus);
  if (!linked && location.hash) history.replaceState(null,'',location.href.split('#')[0]);
  show(linked?focus:visible[0]?.id,linked);
}
function reset() {
  filter='all';
  for (const key of ['search','language','group']) $(key).value='';
  $('order').value='risk';
  refresh();
}
function back() {
  document.body.classList.remove('reading');
  if (location.hash) history.replaceState(null,'',location.href.split('#')[0]);
  buttons.get(current)?.focus({preventScroll:true});
  buttons.get(current)?.scrollIntoView({block:'nearest'});
}
function move(step) {
  const row=visible[visible.findIndex(r=>r.id===current)+step];
  if (row) show(row.id,true);
}
$('search').oninput=()=>refresh();
for (const id of ['language','group','order']) $(id).onchange=()=>refresh();
$('reset').onclick=reset;
$('back').onclick=back;
$('prev').onclick=()=>move(-1);
$('next').onclick=()=>move(1);
$('open-sources').onclick=()=>$('sources').showModal();
$('close-sources').onclick=()=>$('sources').close();
small.addEventListener('change',()=>{
  document.body.classList.toggle('reading',small.matches && !!location.hash);
});
document.addEventListener('keydown',event=>{
  if ($('sources').open || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key==='Escape' && document.body.classList.contains('reading')) back();
  if (event.target.matches('input,select')) return;
  if (event.key==='ArrowLeft' || event.key==='ArrowRight') {
    event.preventDefault();
    move(event.key==='ArrowLeft'?-1:1);
  }
  if (event.key==='/' && !document.body.classList.contains('reading')) {
    event.preventDefault();
    $('search').focus();
  }
});
refresh(location.hash.slice(1));
</script>
</body>
</html>
"""


def render(*, archive=False):
    raw = json.dumps(build(), ensure_ascii=False, separators=(",", ":"))
    if re.search(r"/Users/|/home/|file://|[cpqs][12]-[0-9a-f]{32}", raw):
        raise ValueError("Unexpected local data in public evidence")
    # Keep the original layout only when reproducing the archived HTML byte for byte.
    out = archive_root() / "v2"
    source = "../../tests/quality/acceptance-v2.json" if archive else "../quality/acceptance-v2.json"
    reports = source_links("验收报告", out, [
        ("../../VALIDATION_V2.md", "六阶段验收结论", out.parent.parent / "VALIDATION_V2.md"),
        ("case-changes.md", "首轮变动与未解清单", out / "case-changes.md"),
        ("integrations.md", "接入验证与桌面首测", out / "integrations.md"),
    ], archive=archive)
    page = PAGE.replace("__REPORTS__", reports).replace("__QUESTIONS__", source)
    return page.replace("__EVIDENCE__", raw.replace("<", r"\u003c").replace(">", r"\u003e"))


if __name__ == "__main__":
    page = render()
    (archive_root() / "v2/index.html").write_text(page, encoding="utf-8")
    print(f"Built 300 paired cases · {len(page.encode()):,} bytes")
