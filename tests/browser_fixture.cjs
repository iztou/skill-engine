// Serve the real console against a private inventory. Generated filters and Chrome
// inherit this same disposable home. No user registry or installed skills are needed.
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

function startConsole(tmp, workspace = tmp) {
  const project = path.resolve(__dirname, '..');
  const home = path.join(tmp, 'fixture-home');
  fs.mkdirSync(home);
  Object.assign(process.env, {HOME: home, CODEX_HOME: path.join(home, '.codex'),
                              PYTHONNOUSERSITE: '1', PYTHONPATH: project});
  delete process.env.SKILL_ENGINE_CAPABILITIES;
  delete process.env.SKILL_ENGINE_PROFILE;
  const python = path.join(project, '.venv/bin/python');
  const args = ['-B', '-s', '-c', fixture, 'console', '--workspace', workspace];
  const model = path.join(project, '.models/mini');
  if (fs.existsSync(path.join(model, 'model_quantized.onnx'))) {
    args.push('--model', model, '--cache', path.join(home, 'cache'));
  } else {
    // The generic email task needs an explicit cue in keyword-only mode.
    const hints = path.join(home, 'hints.json');
    fs.writeFileSync(hints, JSON.stringify({'email-drafter':['致歉的邮件']}));
    args.push('--hints', hints);
  }
  return spawn(fs.existsSync(python) ? python : 'python3', args,
               {cwd: home, stdio: ['ignore', 'ignore', 'pipe']});
}

const fixture = String.raw`
from pathlib import Path
import json, sqlite3, sys
from skill_engine import sources
from skill_engine.cli import main

home = Path.home()
manager = home / ".skills-manager"
manager.mkdir()
def guide(root, name, body, version='1.0'):
    base = home / root / name
    base.mkdir(parents=True)
    (base / "SKILL.md").write_text(
        f'---\nname: {name}\ndescription: {body.splitlines()[0]}\nmetadata:\n  version: "{version}"\n---\n{body}\n',
        encoding='utf-8')
    return base

db = sqlite3.connect(manager / "skills-manager.db")
db.executescript("""
CREATE TABLE skills (id,name,description,central_path,enabled,status);
CREATE TABLE skill_tags (skill_id,tag);
CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
""")
for name, summary in [
    ("modeldial", "查一下模型排名，比较模型排名和服务质量趋势。"),
    ("email-drafter", "写一封致歉邮件，说明原因及后续行动。"),
    ("fact-checker", "核实网传消息，给出可追溯的证据。"),
    ("code-reviewer", "审查代码变更。"),
    ("data-analyst", "分析数据。"),
    ("ego-browser", "用浏览器打开网站并截图。"),
]:
    folder = guide(manager / "skills", name, summary + "\nUse the local demo inventory and report the evidence.",
                   "2.3.0" if name == "ego-browser" else "1.0")
    db.execute("INSERT INTO skills VALUES (?,?,?,?,1,'ok')", (name, name, summary, str(folder)))
db.commit()
db.close()

# Emulate the app's versioned bundle and the shared entry without touching /Applications.
sources.EGO_ROOT = home / "Applications/ego lite.app/Contents/Frameworks/ego Framework.framework/Versions"
app = guide(sources.EGO_ROOT / "1.0.0/Resources/ego-skills", "ego-browser", "打开网站并截图。", "2.3.1")
for link in (".local/share/ego/ego-skills", ".agents/skills/ego-browser"):
    (home / link).parent.mkdir(parents=True)
    (home / link).symlink_to(app)

guide(".claude/skills", "v4-best-practices", "Version four guidelines.")
guide(".codex/plugins/cache/demo/mobile/1.0/skills", "swift-testing", "Write a test.")
guide("Applications/OpenBot.app/Contents/Resources/skills", "openbot-charts", "Build a chart.")
for folder, version in ((".claude/plugins/cache/demo/tool/2.0/skills", "2.0"),
                        (".cursor/plugins/local/tool/skills", "1.0")):
    plugin = guide(folder, "tool-guide", "Tool guide " + version).parents[1] / ".codex-plugin"
    plugin.mkdir()
    (plugin / "plugin.json").write_text(json.dumps(dict(name="tool", version=version,
        author=dict(name="Vendor"), repository="https://example.invalid/vendor/tool")))
guide(".claude/plugins/cache/demo/model/1.0/skills", "modeldial", "Alternative model catalog.")
# Compare both a catalogue placeholder and equally capable manuals.
guide("Applications/Open Design.app/Contents/Resources/open-design/skills", "widget",
      "# Widget\n## What it does\nCreate illustrated navigation layouts.\n## Source\nExample\n## How to use\n"
      "This catalogue entry advertises the skill in OpenDesign. Please install the upstream bundle.")
guide(".claude/skills", "widget",
      "# Widget\n## Setup\nCreate illustrated navigation layouts with the drawing tool.\n## Export\nWrite the output to disk.")
guide(".claude/skills", "manual-guide", "Use the original package.")
guide(".cursor/skills", "manual-guide", "Use the alternative package.")
for vendor, marker in (("TencentDocs", "openpyxl 直写"), ("WorkBuddy", "sheet-agent")):
    guide(f"Applications/{vendor}.app/Contents/Resources/skills", "tencent-docs-sheet-generation",
          "腾讯文档生成工作簿，按季度汇总数据。\n" + marker)
sys.exit(main())
`;
module.exports = {startConsole};
