"""Opt-in desktop experiment. Run one slot (0..4) per process from the repository root.

Uses a real model. Stdout includes private local command metadata and test replies.
Do not publish raw logs. Only aggregate answer and usage metrics belong in reports.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import time
import traceback

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--slot', type=int, required=True, choices=range(5))
    parser.add_argument('--desktop', default='/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex')
    args = parser.parse_args()
    slot, bin = (args.slot, args.desktop)
    root = Path(__file__).resolve().parents[1]
    if Path.cwd().resolve() != root:
        parser.error('Run from the Skill Engine root')
    sys.path[:0] = [str(root / 'tests'), str(root)]
    import replay_desktop_v2 as d
    from skill_engine.hybrid import HybridSession
    from skill_engine.sections import initial
    cases = json.loads((root / 'tests/hybrid_cases.json').read_text(encoding='utf-8'))
    digest = hashlib.sha256(json.dumps(cases, ensure_ascii=False).encode()).hexdigest()
    if digest != 'e46c376780e291f2a746106c3ea27b730e938f1a70d44ceb6329fa34f974a16c':
        parser.error('Unexpected experiment corpus')
    r = Path.cwd()
    tmp = tempfile.TemporaryDirectory()
    cache = Path(tmp.name)
    shutil.copy(r / '.cache/mini-v1.sqlite', cache)
    s = d.Service(Path.home() / '.skills-manager', 'codex', workspace=d.WorkspaceView(r / '.console'), source='desktop', model=r / '.models/mini', cache=cache)

    def snap():
        return [hashlib.sha256((Path.home() / '.codex' / p).read_bytes()).hexdigest() for p in ['AGENTS.md', 'hooks.json', 'config.toml']] + [hashlib.sha256(str(sorted(((p.name, str(p.resolve())) for p in (Path.home() / base).iterdir()))).encode()).hexdigest() for base in ['.agents/skills', '.codex/skills']]
    before = snap()

    def tool(name, key, desc):
        return dict(type='function', name=name, description=desc, deferLoading=False, inputSchema=dict(type='object', properties={key: dict(type='string')}, required=[key], additionalProperties=False))

    def search(c, query):
        hits = s.call('search', dict(query=query, limit=5), record=False)['matches']
        vals = {h['name']: h for h in hits if h['mode'] in ('resident', 'on_demand')}
        c.allowed.update(vals)
        c.record.setdefault('hits', []).append(list(vals))
        return '\n'.join((h['name'] + ' ' + h['summary'] for h in vals.values())) or '无匹配'

    class Test(d.Client):

        def handle(self, m):
            p = m.get('params', {})
            if m.get('method') == 'thread/tokenUsage/updated':
                self.record['tokens'] = p['tokenUsage']['total']
            if m.get('method') == 'hook/completed':
                if any((d.MARK in x.get('text', '') for x in p['run'].get('entries', []))):
                    self.record['contamination'] = True
            if m.get('method') == 'item/completed':
                x = p['item']
                if x['type'] == 'commandExecution':
                    self.record['tools'].append([x.get('command', '')[:220], x.get('exitCode'), len((x.get('aggregatedOutput') or '').encode())])
                elif x['type'] not in ('agentMessage', 'reasoning', 'userMessage', 'dynamicToolCall'):
                    self.record['tools'].append(x['type'])
            return super().handle(m)

        def dynamic(self, m):
            p = m['params']
            text = 'unavailable'
            ok = False
            try:
                assert p['threadId'] == self.thread
                if arm == 'E':
                    text = self.hybrid.dispatch(p['tool'], p['arguments'])
                    if p['tool'] == 'load_skill':
                        guide = next((g for g, v in self.hybrid.offers.items() if v == p['arguments']['reference']))
                        self.record.setdefault('reads', []).append([guide.name, guide.label, len(text.encode())])
                elif p['tool'] == 'search_skills' and arm == 'D':
                    text = search(self, p['arguments']['query'])
                elif p['tool'] == 'load_skill':
                    h = self.allowed[p['arguments']['name']]
                    a = s.call('load', dict(name=h['id'], query=q), record=False)
                    assert a['name'] == h['name']
                    text = initial(s, dict(a, selected=h['name']), q, r / 'engine')
                ok = bool(text)
            except Exception as e:
                text = 'unavailable: ' + type(e).__name__
            self.record['tools'].append([p['arguments'], ok, len(text.encode())])
            out = dict(success=ok, contentItems=[dict(type='inputText', text=text)])
            if p.get('supportedResultFormat') == 'structuredContent':
                out = dict(success=True, structuredContent=dict(context=text))
            self.send(dict(id=m['id'], result=out))

    def timeout(*a):
        raise TimeoutError()
    signal.signal(signal.SIGALRM, timeout)
    for i, (q, _, __) in enumerate(cases):
        for arm in 'ABCDE':
            if (i + 'ABCDE'.index(arm)) % 5 != slot:
                continue
            c = None
            try:
                signal.alarm(75)
                c = Test(bin)
                params = dict(cwd=str(r), ephemeral=True, sandbox='read-only', approvalPolicy='never', model='gpt-6.3-astra')
                ctx = ''
                t = time.monotonic()
                if arm == 'B':
                    a = s.call('route', dict(query=q, limit=1, read=True), record=False)
                    c.record['route'] = [a['decision'], a.get('selected')]
                    if a['decision'] == 'select':
                        ctx = initial(s, a, q, r / 'engine', usage={})
                c.allowed = {}
                if arm in 'CD':
                    params['dynamicTools'] = [tool('load_skill', 'name', '按名称读取本轮检索候选的本地技能正文。需要更多段可按返回说明只读补读。')]
                    if arm == 'C':
                        ctx = '可选本地指南，按需用 load_skill 读取一项或多项，也可忽略。\n' + search(c, q)
                    else:
                        params['dynamicTools'].append(tool('search_skills', 'query', '用自然语言在本机专用技能库搜索操作规范和课程资料，返回候选摘要，可按子任务多次搜索。'))
                if arm == 'E':
                    c.hybrid = HybridSession(s, q)
                    ctx = c.hybrid.initial()
                    params['dynamicTools'] = c.hybrid.definitions()
                c.record.update(extra=len(ctx.encode()), prep=round((time.monotonic() - t) * 1000))
                params['developerInstructions'] = '只读作答。只可用当前原生已列出的技能正文、本轮附带的资料和本轮提供的专用查询及补读入口。不用 skill-discovery 或其他外部索引，不遍历目录，不查项目源码、测试或历史记录，不联网、不委派、不写入、不执行业务动作。通用任务直接完成。本机专有资料不足写未知，勿猜。按题目顺序简短回答。' + ('\n' + ctx if ctx else '')
                a = c.call('thread/start', params)
                assert not a['thread'].get('path') and a['model'] == params['model']
                c.thread = a['thread']['id']
                c.submit(q)
                print(json.dumps(dict(i=i + 1, arm=arm, answer=c.replies[-1][:600] if c.replies else '', **c.record), ensure_ascii=False), flush=True)
            except Exception as e:
                print(i + 1, arm, 'ERROR', str(e)[:120], flush=True)
                traceback.print_exc(limit=2)
            finally:
                signal.alarm(0)
                if c:
                    c.close()
    print('unchanged', [a == b for a, b in zip(before, snap())])
    tmp.cleanup()
if __name__ == '__main__':
    main()
