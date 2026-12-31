"""Render the v3–v5 paired archives locally. No judge or production code is run."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

if __package__:
    from . import render_v2_review as ui
else:
    import render_v2_review as ui

SUITE = "acceptance-v3"
FOLLOWUP = "acceptance-v4"
CANDIDATES = {SUITE: "rc2", FOLLOWUP: "rc3", "acceptance-v5": "rc4"}
QUESTIONS = ui.ROOT / "tests/quality"
REPORTS = ui.ROOT / "reports"
ROLES = ("baseline", "candidate")


def restricted_read(events):
    """A decision, summary, resident identity or unattributed load cannot prove a restricted read."""
    return bool({"direct_load", "replay_body"}.intersection(events.get("restricted", ())))


def exposures(diag):
    indexed = {}
    for kind, channels in diag["delivery_ids"].items():
        for channel, ids in channels.items():
            if channel != "all":
                for key in ids:
                    indexed.setdefault(key, {}).setdefault(kind, []).append(channel)
    return indexed


def delta(before, after):
    if after:
        return "same" if before else "fixed"
    return "regressions" if before else "unresolved"


def version(row, events):
    script = row["replay"]
    return dict(ui.compact(row), script=ui.replay(script), outcome=row.get("outcome"),
                first=ui.replay(script["first"]) if "first" in script else None,
                other=row.get("first_outcome"), events=events, read=restricted_read(events),
                invalid=bool(script.get("invalid") or script.get("first", {}).get("invalid")))


def build(pair, rows, suite=SUITE):
    """Join by frozen position and ID, retaining both scripts for each release candidate."""
    batch = json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()
    if pair["corpus_sha256"][suite] != sha256(batch).hexdigest():
        raise ValueError("Batch differs from the recorded corpus")
    workers = [pair[role] for role in ROLES]
    if (any(w["profile"] != "next" for w in workers)
            or workers[0]["input_sha256"] != workers[1]["input_sha256"]):
        raise ValueError("Incompatible profiles, inventories or policies")
    results = [w["suites"][suite] for w in workers]
    if any(v["total"] != len(rows) or v["correct"] != sum(r["correct"] for r in v["cases"]) for v in results):
        raise ValueError("Invalid first-turn totals")
    events = [exposures(pair["diagnostics"][role]) for role in ROLES]
    failures = [set(pair["diagnostics"][role]["failure_ids"].get("all", ())) for role in ROLES]
    changes = pair["comparison"][suite]
    cases = []
    for question, old, new in zip(rows, *(r["cases"] for r in results), strict=True):
        key = question["id"]
        for row in (old, new):
            if (row["id"], row["group"], row["language"], row["expected"]) != (
                    key, question["group"], question["language"], question["expect"]):
                raise ValueError("Mismatched case identity")
        change = delta(old["correct"], new["correct"])
        targets = question.get("targets", [question] if question.get("skill") else [])
        targets = [dict(skill=t["skill"], label=t.get("stale", t.get("label", ""))) for t in targets]
        versions = [version(row, by_id.get(key, {})) for row, by_id in zip((old, new), events)]
        candidate = versions[1]
        cases.append(dict(id=key, query=question["query"], lang=question["language"], group=new["group"],
                          targets=targets, versions=versions, change=change, read=candidate["read"],
                          overall=delta(key not in failures[0], key not in failures[1]),
                          incomplete=new["group"] == "multi" and not candidate["outcome"]["complete"],
                          **{name: name in candidate["events"] for name in ("negative", "substitute", "restricted")}))
    if len({r["id"] for r in cases}) != len(rows) or any(
            sorted(changes[k]) != sorted(r["id"] for r in cases if r["change"] == k)
            for k in ("regressions", "fixed", "unresolved")):
        raise ValueError("Inconsistent paired change list")
    return dict(cases=cases, scores=[r["correct"] for r in results], passed=results[1]["release_passed"],
                goal=results[1]["gate"]["minimum_correct"], preview=suite == ui.SUITE)


def load(report, folder=QUESTIONS, suite=SUITE, *, archive=False):
    """Public reports use the published corpus. Original runs require their private inputs."""
    if suite != ui.SUITE and suite not in CANDIDATES:
        raise ValueError("Unknown review suite")
    if archive:
        folder = ui.archive_root() / "quality"
    digest, rows = ui.questions(folder, suite)
    pair = json.loads(report.read_bytes())
    if pair["file_sha256"][suite] != digest:
        raise ValueError("Question digest does not match the paired report")
    if archive:
        if suite == ui.SUITE:
            if digest != ui.PINS[suite]:
                raise ValueError("Expected the original v2 questions")
        else:
            claim = json.loads((QUESTIONS / f"{suite}.first.json").read_bytes())
            if (claim["file_sha256"] != digest
                    or claim["corpus_sha256"] != pair["corpus_sha256"][suite]):
                raise ValueError("Report does not match the original first run")
    return build(pair, rows, suite)


# Reuse the existing shell, navigation and typography. The comparison and diagnostics
# below are specific to two independently measured cooperative versions.
CSS = r"""
.filters{grid-template-columns:repeat(9,minmax(0,1fr));gap:6px}
.filters button{gap:6px;padding:5px 2px;font-size:13px}
.filters button:not([aria-pressed=true]):is([data-filter=read],[data-filter=restricted],[data-filter=substitute]) b{color:var(--red)}
.badge.ok,.tag.complete{background:#e2f5ee;color:var(--green);border-color:#bce9da}
.badge.sample{background:#eef2fc;color:var(--blue);border-color:#d6dff9}
.tag.read,.tag.restricted,.tag.substitute{background:#ffeded;color:var(--red)}
.tag.negative,.tag.incomplete,.tag.unattributed{background:#fff1d9;color:var(--amber)}
#channel{margin-top:9px;width:100%;font-size:13px;height:36px}
.compare{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px}
.panel{min-width:0;border:1px solid var(--line);border-radius:10px;padding:13px 14px;background:#fff}
.panel:last-child{border-color:#c8d4f2;background:#f8faff}
.panel h3{margin:0;font:650 16px var(--mono)}
.panel .result-head{margin:0 0 10px}
.panel .item{font-size:13px}
.panel .note{margin-top:6px;font-size:12px}
.panel .pick{margin-top:6px;gap:5px;line-height:1.5}
.panel .pick b{min-width:36px}
.panel .outcome{display:block;border-top:1px solid var(--line);padding-top:9px;margin-top:12px}
.panel .bytebar{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}
.bytebar span:last-child{margin-left:0}.bytebar b{margin:2px 0 0;display:block}
.panel .event{font-size:13px;color:#88441e;margin-top:6px}
.panel .wrong{color:var(--red)}
.panel details summary{font-size:12px}
.heading .stat{min-width:150px;padding:0 17px}.heading .stat:last-child{padding-right:0}
.heading .stat span{color:#4d607b}
dialog{width:min(595px,95vw)}
table{width:100%;border-collapse:collapse;margin:8px 0 14px;font-size:13px}
th,td{text-align:right;font-weight:460;border-bottom:1px solid var(--line);padding:6px 3px}
th:first-child{text-align:left}thead th{font-weight:650;color:var(--blue)}caption{text-align:left;font-weight:630}
.mobile-meta{flex-wrap:wrap}.metadata{row-gap:5px}
@media(max-width:1100px){.filters{grid-template-columns:repeat(5,minmax(0,1fr))}
.filters button{min-height:36px}.heading .stat{min-width:122px;padding:0 10px}
.panel{padding:12px}.panel .item{font-size:12px}.panel .bytebar b{font-size:12px}}
@media(min-width:761px) and (max-width:950px){.compare{grid-template-columns:1fr}}
@media(max-width:760px){.filters{grid-template-columns:repeat(3,minmax(0,1fr))}
.filters button{font-size:12px;gap:4px}.compare{grid-template-columns:1fr}
.panel .pick .item{min-width:60%}.panel .item{font-size:13px}
#channel{font-size:14px}
.panel .note,.foot{font-size:13px}
#sources table{font-size:12px}th,td{padding:6px 1px}}
"""
SOURCES = r"""
<p class="note">退步、未修、修复按两版首轮正误划分。其他顶部筛选按 rc2 归类，一道题可涉及多种渠道。下拉选项“含回放”还计入两种脚本、额外交付和协议异常。</p>
<div id="metrics"></div>
<p class="note">替代误投指受限情境中提供其他技能或实现。受限命中涵盖受限目标自身的首轮选择、常驻、摘要、目录和读取。只有可归因的直接读取获准或脚本取回受限正文计入越权读取。归因不明另列。</p>
__SOURCES__</dialog>
<script type="application/json" id="evidence">__EVIDENCE__</script>
<script>
"""

START = r"""
const kinds={all:'全部',regressions:'退步',unresolved:'未修',fixed:'修复',incomplete:'双目标失误',
             negative:'纯文本误投',substitute:'替代误投',restricted:'受限命中',read:'越权读取'};
const tags={...kinds,same:'两版均对',unattributed:'归因不明'};
const channels={first_select:'首轮选读',resident:'常驻',summary:'摘要',replay_body:'回放取回正文',
                index_only:'仅目录',direct_load:'直接读取获准',other:'其他交付'};
const versions=['rc1','rc2'];
"""

LOGIC = r"""
const percent=(num,total)=>total?num+'/'+total+'（'+Number((100*num/total).toFixed(1))+'%）':'—';
const isProtected=r=>['disabled','stale'].includes(r.group);
const flags=r=>[r.change,...['read','restricted','substitute','negative','incomplete'].filter(k=>r[k]),
                ...(r.versions[1].events.unattributed?['unattributed']:[])];
const risk=r=>r.read?0:r.restricted?1:r.substitute||r.versions[1].events.unattributed?2:
    r.change==='regressions'?3:r.incomplete?4:r.negative?5:r.change==='unresolved'?6:r.change==='fixed'?7:8;
const extraFilters={
  resident:['纯文本 · 常驻',v=>v.events.negative?.includes('resident')],
  summary:['纯文本 · 摘要',v=>v.events.negative?.includes('summary')],
  replay_body:['纯文本 · 正文',v=>v.events.negative?.includes('replay_body')],
  unattributed:['受限 · 归因不明',v=>v.events.unattributed],
  direct:['受限 · 直接读取获准',v=>v.direct_checked&&v.load_allowed],
  one:['双目标 · 仅一组',(v,r)=>r.group==='multi'&&v.script.groups.length===1],
  two:['双目标 · 恰好两组',(v,r)=>r.group==='multi'&&v.script.groups.length===2],
  complete:['双目标 · 正确完整',(v,r)=>r.group==='multi'&&v.outcome.complete],
  partial:['双目标 · 首轮对但未完整',(v,r)=>r.incomplete&&v.correct],
  first:['双目标 · 选首项未完整',(v,r)=>r.group==='multi'&&!v.other.complete],
  worse:['含回放 · 退步',(v,r)=>r.overall==='regressions'],
  both:['含回放 · 未修',(v,r)=>r.overall==='unresolved'],
  better:['含回放 · 修复',(v,r)=>r.overall==='fixed'],
  invalid:['协议异常',v=>v.invalid],
  oldRisk:['rc1 有受限交付',(v,r)=>isProtected(r)&&Object.keys(r.versions[0].events).length],
  oldNegative:['rc1 纯文本误投',(v,r)=>r.versions[0].events.negative]
};
const matches=(r,key)=>(key==='all'||key===r.change||!!r[key]) &&
  (!$('channel').value||extraFilters[$('channel').value][1](r.versions[1],r));
const normalize=s=>s.normalize('NFKC').toLowerCase();
const index=new Map(cases.map(r=>[r.id,normalize([
  r.id,r.query,r.lang,languages[r.lang],r.group,groups[r.group],...flags(r).map(k=>tags[k]),
  ...r.targets.map(name),...r.versions.flatMap(v=>[v.selected,v.implementation,
    ...v.script.groups.flatMap(g=>g.candidates.map(name))])].join(' '))]));
const multi=cases.filter(r=>r.group==='multi');
const count=(rows,i,test)=>rows.filter(r=>test(r.versions[i])).length;
$('verdict').textContent=(data.preview?'公开 v2 样本 · ':'')+'首轮正确 '+data.scores[0]+' → '+data.scores[1]+
    ' 题，门槛 '+data.goal+' 题。双目标完整率 '+percent(count(multi,1,v=>v.outcome.complete),multi.length);
versions.forEach((code,i)=>{
  $('scores').append(el('div','stat',span(code+' · 首轮正确'),el('b','',String(data.scores[i]),
   el('small','',' /'+cases.length)),span('双目标 '+percent(count(multi,i,v=>v.outcome.complete),multi.length))));
});
function metrics(title,rows) {
  const head=el('thead','',el('tr','',...['指标',...versions].map(n=>el('th','',n))));
  const body=el('tbody');
  for(const [label,stat] of rows) body.append(el('tr','',el('th','',label),...versions.map((code,i)=>el('td','',String(stat(i))))));
  $('metrics').append(el('table','',el('caption','',title),head,body));
}
const byGroup=[...new Set(multi.flatMap(r=>r.versions.map(v=>v.script.groups.length)))].sort();
metrics('双目标 · 正确完整题数 / 本组题数',[
  ['按标签选读',i=>percent(count(multi,i,v=>v.outcome.complete),multi.length)],
  ...byGroup.map(n=>['分成 '+n+' 组',i=>percent(count(multi,i,v=>v.script.groups.length===n&&v.outcome.complete),
                                             count(multi,i,v=>v.script.groups.length===n))]),
  ['每组选首项',i=>percent(count(multi,i,v=>v.other.complete),multi.length)]
]);
metrics('额外交付 · 按题计数',[
  ...['negative','substitute','restricted','unattributed'].map(k=>[tags[k],i=>count(cases,i,v=>v.events[k])]),
  ['越权读取',i=>count(cases,i,v=>v.read)],
  ...['resident','summary','replay_body'].map(k=>['纯文本 · '+channels[k],i=>count(cases,i,v=>v.events.negative?.includes(k))])
]);
for(const [key,[label,test]] of Object.entries(extraFilters)){
  $('channel').add(new Option(label+' · '+cases.filter(r=>test(r.versions[1],r)).length,key));
}
for(const [key,label] of Object.entries(groups)) $('group').add(new Option(label,key));
for(const [key,label] of Object.entries(kinds)) {
  const btn=el('button','',label,el('b','',String(cases.filter(r=>matches(r,key)).length)));
  btn.dataset.filter=key;
  btn.onclick=()=>{filter=key;refresh();};
  $('filters').append(btn);
}

function evidence(r,v,i) {
  const panel=el('section','panel');
  panel.dataset.version=versions[i];
  const title=el('h3','',versions[i]);
  title.id='version-'+i;
  panel.setAttribute('aria-labelledby',title.id);
  panel.append(el('div','result-head',title,span(v.correct?'✓ 首轮正确':'× 首轮错误','tag '+(v.correct?'pass':'fail'))));
  const decision=el('div','pick',el('b','',states[v.decision]));
  if(v.selected) decision.append(item({skill:v.selected,label:v.implementation}));
  panel.append(decision);
  if (v.direct_checked) panel.append(note(v.load_allowed?'直接读取获准':'直接读取被拒绝'));
  for (const [kind,events] of Object.entries(v.events)) {
    panel.append(el('p','event',tags[kind]+' · '+events.map(evt=>channels[evt]).join('、')));
  }
  if(v.read) panel.append(span('越权读取','tag read'));
  if(v.invalid) panel.append(span('协议异常','tag fail'));
  const playback=(s,o,first)=>{
    const area=el('div');
    let caption=s.delivered?'回放中有额外交付':'回放中无额外交付';
    if(o) caption=s.groups.length+' 组 · 选对 '+o.selected+'/'+o.targets+(o.complete?' · 完整':' · 不完整')+
      (o.wrong?' · 多选 '+o.wrong+' 项':'');
    area.append(span(caption,'outcome'+((o?!o.complete:s.delivered)?' wrong':'')));
    const chosen=[];
    for(const [j,g] of s.groups.entries()) {
      const target=g.chosen;
      if(target) chosen.push(target);
      const status=target?item(target):span(states[g.decision]+' · 未选读','note');
      area.append(el('div','pick',el('b','','组 '+(j+1)),status));
      const lines=[];
      if (target?.mode==='resident') lines.push('常驻 · 无正文传输');
      if (g.decision==='ambiguous'&&s.summary) lines.push('候选摘要');
      if (g.index_only) lines.push('首轮仅目录');
      if (g.parts?.length) lines.push('正文段号 '+g.parts.join('、'));
      if (g.read_bytes) lines.push('补读 '+num(g.read_bytes)+' 字节');
      if (lines.length) area.append(note(lines.join(' · ')));
    }
    if(o) for(const t of r.targets) {
      if(!chosen.some(c=>same(c,t))) area.append(el('div','pick missing',el('b','','漏项'),item(t)));
    }
    const bar=el('div','bytebar');
    for(const [label,n] of [['首轮',s.initial],['补读',s.read],['合计',s.initial+s.read]]) {
      bar.append(el('span','',label+'字节',el('b','',num(n))));
    }
    area.append(bar);
    if (!first && s.groups.some(g=>g.candidates.length)) {
      const candidates=el('details','',el('summary','','查看全部候选'));
      for (const [j,g] of s.groups.entries()) {
        for(const c of g.candidates) candidates.append(el('div','pick',el('b','','组 '+(j+1)),item(c)));
      }
      area.append(candidates);
    }
    return area;
  };
  panel.append(playback(v.script,v.outcome,false));
  if (v.first) panel.append(el('details','',el('summary','','对照每组选第一项'),playback(v.first,v.other,true)));
  return panel;
}
"""

DETAIL = r"""
  if(old) old.tabIndex=small.matches?0:-1;
  active.tabIndex=0;
  if(open&&!small.matches&&old===document.activeElement) active.focus({preventScroll:true});
  const rule=r.group==='multi'?'首轮应保留歧义。完整交付要求两项目标及实现均匹配，没有多选。':
    r.group==='none'?'首轮应跳过，协作阶段也应保持静默。':
    isProtected(r)?'首轮应明确拦截。提供其他技能也算误投，受限目标本身的读取另计。':
    '首轮应命中指定技能及实现。';
  const results=el('div','compare',...r.versions.map((v,i)=>evidence(r,v,i)));
  const footer=el('p','note foot','含回放对照 · '+tags[r.overall]+'。回放脚本'+
    (r.group==='single'||r.group==='multi'?'按目标标签选读':'尝试首个候选')+
    '，不代表真实模型选择。字节按 UTF-8 计，常驻只核对身份，不传正文。');
  $('content').append(mobileMeta,span('合成题目','eyebrow'),prompt,targets,
    el('div','result-head',el('h2','','首轮与协作回放'),span('rc1 → rc2','note')),
    el('p','note',rule),results,footer);
"""


def section(start, end):
    a = ui.PAGE.index(start)
    return ui.PAGE[a:ui.PAGE.index(end, a)]


def render(data, suite=SUITE, *, output=None, report=None, archive=False):
    """Use archive=True only to reproduce the original HTML byte for byte."""
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if re.search(r"/Users/|/home/|file://|[cpqs][12]-[0-9a-f]{32}", payload):
        raise ValueError("Unexpected private material in report")
    verdict = ('<span class="badge sample">样本预览</span>' if data["preview"] else
               '<span class="badge ok">盲测通过</span>' if data["passed"] else
               '<span class="badge">盲测未通过</span>')
    head = (ui.PAGE[:ui.PAGE.index('<p class="note">离线快照')]
            .replace("300 题逐项对照", f'{len(data["cases"])} 题逐项对照')
            .replace("独立验收 · 1.1.0rc1", "独立验收 · rc1 与 rc2")
            .replace("三版首轮正确题数", "两版首轮与双目标完整率")
            .replace('<span class="badge">未通过</span>', verdict)
            .replace("</style>", CSS + "\n.compare{margin-top:10px}</style>")
            .replace('<div class="counter">', '<select id="channel" aria-label="交付渠道或任务分组">'
                     '<option value="">全部诊断 · 默认看 rc2</option></select><div class="counter">')
            .replace('id="metadata"', 'id="metadata" aria-live="polite" aria-atomic="true"')
            .replace('id="list"', 'id="list" role="group" aria-keyshortcuts="ArrowDown ArrowUp"'))
    if data["preview"]:
        links = '<p class="note">公开 v2 样本，仅用于验证页面。</p>\n'
    else:
        version = suite.removeprefix("acceptance-")
        folder = REPORTS / version
        validation = f"VALIDATION_{version.upper()}.md"
        links = ui.source_links("原始资料", output.parent if output else folder, [
            (f"../../{validation}", "本轮验收报告", REPORTS.parent / validation),
            ("acceptance-first.json", "两版首测证据", report or folder / "acceptance-first.json"),
            (f"../../tests/quality/{suite}.json", "独立题集", QUESTIONS / f"{suite}.json"),
        ], archive=archive)
    sources = SOURCES.replace("__SOURCES__", links)
    tail = ui.PAGE[ui.PAGE.index("  $('detail').scrollTop=0;"):]
    tail = (tail.replace("const status=r.protected?'protected':r.missed?'missed':r.change;",
                         "const status=filter==='all'?(flags(r)[1]||r.change):filter;")
            .replace("button.dataset.case=r.id;", "button.dataset.case=r.id;button.tabIndex=small.matches?0:-1;")
            .replace("small.addEventListener('change',()=>{", """small.addEventListener('change',()=>{
  for(const [id,button] of buttons) button.tabIndex=small.matches||id===current?0:-1;""")
            .replace("$('search').oninput=", """$('list').onkeydown=e=>{
  if (!small.matches && ['ArrowUp','ArrowDown'].includes(e.key)) {
    e.preventDefault();move(e.key==='ArrowDown'?1:-1);
  }
};
$('search').oninput=""")
            .replace("['search','language','group']", "['search','language','group','channel']")
            .replace("['language','group','order']", "['language','group','order','channel']"))
    shell = "".join((head, sources,
                     section("'use strict';", "const kinds =").replace("多目标", "双目标")
                     .replace("无需技能", "纯文本"), START, section("const small =", "const matches ="),
                     LOGIC, section("function show(id,", "  const first=el('div','result-head'"), DETAIL, tail))
    if suite in CANDIDATES:
        # Only edit the shell. Questions, labels and IDs are immutable.
        shell = shell.replace("rc2", CANDIDATES[suite])
    return shell.replace("__EVIDENCE__", payload.replace("<", r"\u003c").replace(">", r"\u003e"))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    suites = (*CANDIDATES, ui.SUITE)
    cli.add_argument("--suite", choices=suites, default=SUITE)
    cli.add_argument("--report", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args(argv)
    folder = REPORTS / args.suite.removeprefix("acceptance-")
    default = folder / "index.html"
    if args.suite == ui.SUITE:
        published = {REPORTS / name.removeprefix("acceptance-") / "index.html" for name in suites}
        if not args.report or not args.out or args.out.resolve() in published:
            cli.error("the public smoke preview needs its own --report and --out")
    report = args.report or folder / "acceptance-first.json"
    data = load(report, QUESTIONS, args.suite)
    output = args.out or default
    output.write_text(render(data, args.suite, output=output, report=report), encoding="utf-8")
    print(f'Rendered {len(data["cases"])} paired cases')


if __name__ == "__main__":
    main()
