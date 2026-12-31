#!/usr/bin/env python3
"""Real offline Manager pilot in a fresh macOS sandbox, never an existing deployment."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skill_engine import composition as data, composition_builder as builder
from skill_engine.cli import parser
from skill_engine.composition import NAME, MEMBERS
from skill_engine.composition_sync import Compositions
from skill_engine.console import create_server
from skill_engine.core import Router, Skill
from skill_engine.retrieval import routing_profile
from skill_engine.service import Service
from skill_engine.workspace import Conflict

AGENTS = ["agents_shared", "cline", "warp"]
REPO = "https://github.com/skill-engine-fixture/ponytail"
SANDBOX = "/usr/bin/sandbox-exec"


def check(value, step):
    if not value:
        raise AssertionError(step)


def run(*args, cwd=None):
    return subprocess.run(args, check=True, cwd=cwd, text=True, capture_output=True, timeout=45).stdout


def replay(home, catalog, model, cache):
    """Compare retrieval on identical metadata. No host policy changes or external documents."""
    from skill_engine.governance.inventory import _managed
    rows, _ = _managed(catalog)
    original = tuple(Skill(s["id"], s["name"], s["description"] or "", tuple(s["tags"])) for s in rows)
    current = Service(home, agent="codex", model=model, cache=cache if model else None)
    projection = current.router()
    candidates = tuple(s for s in original if s.name not in MEMBERS) + tuple(projection.catalog.skills)
    check(len(candidates) == len(original)-1, "expected the two originals in the metadata comparison")
    pre = Router(SimpleNamespace(skills=original), semantic=current.index)
    post = Router(SimpleNamespace(skills=candidates, composition=projection.composition), semantic=current.index)
    cases = [r for i in range(1, 16)
             for r in json.loads((ROOT / f"tests/quality/acceptance-v{i}.json").read_text())
             if r.get("expect") == "match" and r.get("skill") in MEMBERS]
    summary = dict(before_entries=len(original), after_entries=len(candidates),
                   cases=len(cases), retrieval="hybrid" if model else "lexical")
    for profile in ("stable", "next"):
        before, after, missed = 0, 0, []
        with routing_profile(profile):
            for case in cases:
                before += pre.route(case["query"]).get("selected") == case["skill"]
                result = post.route(case["query"])
                mode = data.MODES[MEMBERS.index(case["skill"])]
                if result.get("selected") == NAME and result.get("composition", {}).get("mode") == mode:
                    after += 1
                else:
                    missed.append(dict(id=case["id"], reason=result["reason"]))
        summary[profile] = dict(before=before, after=after, missed=missed)
    return summary


@contextmanager
def lab(args):
    if not Path(SANDBOX).is_file():
        raise SystemExit("此真实 CLI 验收需要 macOS sandbox-exec。单元测试不依赖它。")
    real = Path.home().resolve()
    # The only input besides executables is two regular Markdown files.
    with TemporaryDirectory(prefix="engine-composition-", dir="/tmp") as tmp:
        root = Path(tmp).resolve(strict=True)
        user = root / "user"
        work = root / "source.git"
        for name in MEMBERS:
            dst = work / "skills" / name
            dst.mkdir(parents=True)
            raw = data.read_bytes(args.skills / name / "SKILL.md", 96 * 1024)
            (dst / "SKILL.md").write_bytes(raw)
        for sub in (".agents/skills", ".codex/skills", ".warp", ".cline", ".tmp"):
            (user / sub).mkdir(parents=True)
        binary = Path(shutil.copy2(args.cli, root / "skills-manager-cli"))
        profile = ('(version 1)(allow default)(deny network-outbound)'
                   f'(deny file-write* (require-all (require-not (subpath "{root}")) '
                   '(require-not (literal "/dev/null"))))' +
                   "".join(f'(deny file-read* (subpath {json.dumps(str(real / d))}))'
                           for d in (".skills-manager", ".agents", ".codex")))
        manager = root / "manager"
        manager.write_text("#!/bin/sh\nexec " + shlex.join([SANDBOX, "-p", profile, str(binary)]) + ' "$@"\n')
        manager.chmod(0o700)
        env = {k: os.environ[k] for k in ("PATH", "NODE_PATH", "LANG", "LC_ALL", "USER") if k in os.environ}
        env.update(HOME=str(user), CFFIXED_USER_HOME=str(user), TMPDIR=str(user / ".tmp"),
                   CODEX_HOME=str(user / ".codex"), XDG_CONFIG_HOME=str(user / ".config"),
                   XDG_DATA_HOME=str(user / ".local/share"), XDG_CACHE_HOME=str(user / ".cache"),
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(user / ".gitconfig"),
                   GIT_TERMINAL_PROMPT="0", PYTHONDONTWRITEBYTECODE="1")
        with patch.dict(os.environ, env, clear=True):
            yield Trial(root, user, work, manager, profile, args.codex)


class Trial:
    def __init__(self, root, user, work, manager, profile, codex):
        self.root, self.user, self.work = root, user, work
        self.manager, self.profile, self.codex = manager, profile, codex
        self.home, self.target = user / ".skills-manager", user / ".agents/skills"
        self.events = []
        self.native_checks = []

    def cli(self, *args):
        return json.loads(run(self.manager, "--json", *args, cwd=self.user))

    def commit(self, message):
        run("git", "add", "--all", cwd=self.work)
        run("git", "-c", "user.name=Pilot", "-c", "user.email=pilot@example.invalid", "commit",
            "-qm", message, cwd=self.work)
        return run("git", "rev-parse", "HEAD", cwd=self.work).strip()

    def prepare(self):
        run("git", "init", "-q", "-b", "main", cwd=self.work)
        # Skills Manager parses the GitHub subdirectory syntax. Both Git clients resolve
        # this exact fixture repository to a local path. The sandbox also denies network.
        run("git", "config", "--file", self.user / ".gitconfig",
            "url." + self.work.as_uri() + ".insteadOf", REPO + ".git", cwd=self.work)
        self.initial = self.commit("original Markdown copies")
        status = self.cli("repo", "status")
        check(status["base_dir"] == str(self.home) and status["skill_count"] == 0, "fresh database")
        self.cli("agents", "add-custom", "agents_shared", "--path", str(self.target))
        self.ids = {}
        for name in MEMBERS:
            item = self.cli("skills", "install", "--git", REPO + "/tree/main/skills/" + name)
            check(item["source_type"] == "git" and not item["synced"], "Git install")
            self.ids[name] = item["skill_id"]
        flags = [v for client in AGENTS for v in ("--agent", client)]
        self.cli("skills", "deploy", *flags, *self.ids.values())
        self.engine = Compositions(self.home, self.manager)
        self.baseline = data.binding(self.engine.status()["members"])
        self.assert_state("available", native=True)

    def native(self, expected):
        """Start a fresh Codex process, no model request, no Engine adapter or MCP config."""
        cmd = [SANDBOX, "-p", self.profile, self.codex, "app-server", "--listen", "stdio://"]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=self.user,
                              stderr=subprocess.DEVNULL) as proc:
            replies = queue.Queue()

            def receive():
                for line in proc.stdout:
                    msg = json.loads(line)
                    if "id" in msg:
                        replies.put(msg)

            thread = Thread(target=receive, daemon=True)
            thread.start()
            try:
                def request(message):
                    proc.stdin.write(json.dumps(message) + "\n")
                    proc.stdin.flush()
                    if "id" in message:
                        response = replies.get(timeout=15)
                        check(response["id"] == message["id"], "Codex protocol")
                        return response["result"]
                request(dict(id=1, method="initialize", params={"clientInfo": {
                    "name": "composition-pilot", "title": "Pilot", "version": "1"}}))
                request(dict(method="initialized", params={}))
                result = request(dict(id=2, method="skills/list",
                                      params={"cwds": [str(self.user)], "forceReload": True}))
                actual = [v for row in result["data"] for v in row["skills"] if v["name"].startswith("ponytail-")]
                check(sorted(v["name"] for v in actual) == sorted(expected), "native visibility")
                check(all(v["enabled"] and Path(v["path"]).resolve().is_relative_to(self.home / "skills")
                          for v in actual), "native isolation")
                self.native_checks.append(sorted(expected))
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                thread.join(3)

    def assert_state(self, state, *, native=False):
        info = self.engine.status()
        check(info["state"] == state, f"expected {state}, got {info['state']}: {info['message']}")
        check(data.binding(info["members"]) == self.baseline, "original ID and Git sources")
        check(info["agents"] == AGENTS and "codex" in info["shared"], "shared targets")
        expected = [NAME] if info["deployed"] else list(MEMBERS)
        check(sorted(p.name for p in self.target.iterdir()) == expected, "exact native links")
        check(all((self.target / n).is_symlink() and (self.target / n).resolve() == self.home / "skills" / n
                  for n in expected), "targets")
        service = Service(self.home, agent="codex")
        check(sorted(s.name for s in service.router().catalog.skills) == expected, "exact public catalog")
        if native and self.codex:
            self.native(expected)
        record = data.read_state(self.home)
        if record:
            if hasattr(self, "combo_id"):
                check(self.combo_id == record["id"], "single stable local ID")
            self.combo_id = record["id"]
        self.events.append(dict(state=state, names=expected, targets=len(expected)*len(AGENTS),
                                version=info["version"], revisions=[m["revision"] for m in info["members"]]))
        return info

    def apply(self, op):
        plan = self.engine.preview(op)
        check(plan["shared"] and plan["writable"], "explicit scope")
        return self.engine.apply(op, plan["token"])

    def route(self):
        service = Service(self.home, agent="codex")
        for query, mode in (("帮我审查整个项目", "repository"), ("看看这个项目有哪些冗余代码", "repository"),
                            ("Review 一下刚才的修改", "changes"), ("检查这个 PR", "changes"),
                            ("检查上一次提交", "changes"), ("/ponytail-audit", "repository"),
                            ("ponytail-review", "changes")):
            r = service.call("route", dict(query=query, read=True))
            check(r["selected"] == NAME and r["composition"]["mode"] == mode, query)
            path = r["composition"]["file"]
            content = service.call("load", dict(name=NAME, file=path))["document"]["content"]
            check(content == (self.target / NAME / path).read_text(), "matching reference")
        for uid in self.ids.values():
            try:
                service.call("load", dict(name=uid))
            except (PermissionError, ValueError):
                pass
            else:
                raise AssertionError("old member ID was accepted")
        adapter = ROOT / "tools/composition_discovery.py"
        for n in MEMBERS:
            doc = json.loads(run(sys.executable, "-B", adapter, "search", n, "--read", cwd=self.user))
            check(doc["document"]["name"] == NAME, "discovery adapter")

    def update(self, member, note, *, partial=False):
        doc = self.work / "skills" / member / "SKILL.md"
        with doc.open("a", encoding="utf-8") as fp:
            fp.write("\n" + note + "\n")
        head = self.commit("local upstream change")
        uids = [self.ids[member]] if partial else list(self.ids.values())
        reports = self.cli("skills", "update", *uids)
        check(all(not r["error"] and r["update_status"] == "up_to_date" for r in reports), "upstream update")
        check(any(r["skill_id"] == self.ids[member] and r["refreshed"] for r in reports), "new Git bytes")
        check((self.home / "skills" / member / "SKILL.md").read_bytes() == doc.read_bytes(), "upstream bytes")
        if not partial:
            check(all(m["revision"] == head for m in self.engine.status()["members"]), "matching revisions")

    def first_update(self):
        self.assert_state("synced", native=True)
        self.route()
        from skill_engine.governance.analysis import analyze
        report = analyze(self.home)
        check(report["summary"]["combinations"] == 0 and
              all(s["advice"]["retention"] == "keep" for s in report["skills"]), "governance roles")
        self.before = builder.read_package(self.home / "skills" / NAME)
        check(self.before == builder.build({n: self.work / "skills" / n for n in MEMBERS}), "lossless package")
        self.update(MEMBERS[1], "Fixture review rule: check the caller's timeout.")
        self.assert_state("pending")
        check(builder.read_package(self.home / "skills" / NAME) == self.before, "pending keeps published version")

    def first_pass(self, browser, capture):
        if browser:
            self.live_browser(capture)
        else:
            self.apply("create")
            self.first_update()
            self.apply("sync")
            self.assert_state("synced", native=True)
            self.apply("restore")
        self.assert_state("restored", native=True)
        published = builder.read_package(self.home / "skills" / NAME)
        check(published["references/audit.md"] == self.before["references/audit.md"], "unchanged reference")
        check(b"Fixture review rule" in published["references/review.md"], "new review reference")
        check(published["SKILL.md"] != self.before["SKILL.md"], "invalidation")
        check(data.visibility(self.home)["id"] == self.combo_id, "update preserved local ID")

    def live_browser(self, capture):
        args = parser().parse_args(["console", "--home", str(self.home), "--workspace", str(self.root / "ui"),
                                    "--composition-cli", str(self.manager)])
        server, url = create_server(args)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = dict(os.environ, COMPOSITION_ROOT=str(self.root), COMPOSITION_URL=url,
                       COMPOSITION_CAPTURE="1" if capture else "0")
            with subprocess.Popen(["node", ROOT / "tests/composition_live.cjs"], env=env, text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=self.root) as proc:
                ready = queue.Queue()
                Thread(target=lambda: ready.put(proc.stdout.readline().strip()), daemon=True).start()
                try:
                    check(ready.get(timeout=90) == "READY_FOR_UPDATE", "browser create")
                    self.first_update()
                    out, _ = proc.communicate("continue\n", timeout=100)
                    check(proc.returncode == 0 and "RESTORED" in out, "browser sync and restore")
                finally:
                    if proc.poll() is None:
                        proc.kill()
        finally:
            server.shutdown()
            thread.join(3)
            server.server_close()

    def faults(self):
        # Inject the failure after the actual CLI undeploy has succeeded.
        original = self.engine.cli.change

        def fail_once(action, ids, clients, *, dry=False):
            if not dry and action == "deploy" and self.combo_id in ids:
                raise ValueError("injected deploy failure")
            return original(action, ids, clients, dry=dry)

        with patch.object(self.engine.cli, "change", fail_once):
            try:
                self.apply("create")
            except ValueError as exc:
                check("已恢复原部署" in str(exc), "automatic compensation")
            else:
                raise AssertionError("fault did not fire")
        self.assert_state("restored")
        self.apply("create")
        old = self.assert_state("synced")["version"]
        (self.work / "README.md").write_text("Unrelated test change.\n")
        self.commit("other directory")
        self.cli("skills", "update", *self.ids.values())
        check(self.engine.status()["state"] == "pending", "track revision only")
        check(not self.engine.preview("sync")["diff"], "no material change")
        with patch.object(self.engine.cli, "change", side_effect=AssertionError("unexpected deployment")), \
             patch.object(self.engine.cli, "refresh", side_effect=AssertionError("unexpected refresh")):
            self.apply("sync")
        check(self.assert_state("synced")["version"] == old, "unchanged bundle")
        self.update(MEMBERS[0], "Fixture audit rule: describe omitted modules.", partial=True)
        check(self.engine.status()["state"] == "blocked", "partial Git update must block")
        check(builder.digest(builder.read_package(self.home / "skills" / NAME)) == old, "stable after partial update")
        self.cli("skills", "update", *self.ids.values())
        self.assert_state("pending")
        stale = self.engine.preview("sync")
        self.update(MEMBERS[0], "Fixture audit rule: list assumptions.")
        try:
            self.engine.apply("sync", stale["token"])
        except Conflict:
            pass
        else:
            raise AssertionError("stale preview was accepted")
        check(builder.digest(builder.read_package(self.home / "skills" / NAME)) == old, "stale preview")
        # An editor can change the local entry between the CLI's offline check and update.
        raw = self.engine.cli._run
        doc = self.home / "skills" / NAME / "references/review.md"
        published = doc.read_bytes()
        edited = published + b"new local edit\n"

        def edit_after_check(*args):
            response = raw(*args)
            if args[:2] == ("skills", "check"):
                doc.write_bytes(edited)
            return response

        with patch.object(self.engine.cli, "_run", edit_after_check):
            try:
                self.apply("sync")
            except ValueError:
                pass
        check(doc.read_bytes() == edited, "concurrent edit was overwritten")
        doc.write_bytes(published)
        self.apply("recover")
        self.assert_state("pending")
        # Stop the process between the real package refresh and the state commit.
        with patch.object(self.engine, "_commit", side_effect=KeyboardInterrupt):
            try:
                self.apply("sync")
            except KeyboardInterrupt:
                pass
        self.engine = Compositions(self.home, self.manager)
        check(self.engine.status()["state"] == "interrupted", "restart sees interrupted operation")
        check(not Service(self.home).router().catalog.skills, "no leaked members during recovery")
        self.apply("recover")
        check(self.assert_state("pending")["version"] == old, "prior contents restored")
        check(builder.digest(builder.read_package(self.home / "skills" / NAME)) == old, "whole tree rollback")
        self.apply("sync")
        self.assert_state("synced", native=True)
        self.route()
        check(b"list assumptions" in (self.target / NAME / "references/audit.md").read_bytes(), "new audit")
        # Simulate an unexpected local edit and a new upstream attachment. Neither can be auto-applied.
        changed = self.target / NAME / "references/review.md"
        previous = changed.read_bytes()
        changed.write_bytes(previous + b"manual edits\n")
        check(self.engine.status()["state"] == "blocked", "edited local result")
        check(not Service(self.home).router().catalog.skills, "edited bundle not exposed")
        changed.write_bytes(previous)
        asset = self.home / "skills" / MEMBERS[1] / "new-asset.txt"
        asset.write_bytes(b"needs review")
        check(self.engine.status()["state"] == "blocked", "new attachment requires review")
        check(self.engine.preview("restore")["warnings"], "explicit exit after incompatible upstream")
        asset.unlink()
        self.assert_state("synced")
        self.apply("restore")
        self.assert_state("restored", native=True)
        check(len(data.records(self.home)) == 3, "no duplicate library entries")

    def report(self, browser):
        return dict(manager=run(self.manager, "--version", cwd=self.user).strip(),
                    codex=run(SANDBOX, "-p", self.profile, self.codex, "--version",
                              cwd=self.user).strip() if self.codex else None,
                    browser=browser, fixture="offline local Git mirror", native=self.native_checks,
                    initial_revision=self.initial, events=self.events, git_ids_retained=True,
                    local_id_retained=True, route_cases_per_version=7, old_id_access="blocked",
                    rollback=["deployment failure", "interrupted update + restart"],
                    guardrails=["partial update", "stale preview", "edited output",
                                "concurrent edit during refresh", "new attachment"],
                    final="original Git skills redeployed, local composite retained without links")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cli", type=Path, required=True, help="trusted skills-manager-cli 1.51 executable")
    p.add_argument("--skills", type=Path, required=True, help="directory containing the two original guides")
    p.add_argument("--codex", type=Path, help="optional Codex CLI for native discovery checks")
    p.add_argument("--browser", action="store_true", help="use local Playwright and Chrome to drive the first pass")
    p.add_argument("--screenshots", type=Path, help="save three browser screenshots in a new folder")
    p.add_argument("--catalog", type=Path, help="also replay review prompts with a read-only metadata snapshot")
    p.add_argument("--model", type=Path, help="optional local MiniLM directory for the catalog replay")
    args = p.parse_args()
    if args.screenshots and (not args.browser or args.screenshots.exists()):
        p.error("--screenshots requires --browser and a new directory")
    if args.codex:
        args.codex = args.codex.resolve(strict=True)
    with lab(args) as pilot:
        pilot.prepare()
        pilot.first_pass(args.browser, args.screenshots)
        if args.catalog:
            pilot.apply("create")
            comparison = replay(pilot.home, args.catalog, args.model, pilot.root / "vectors")
            pilot.apply("restore")
            pilot.assert_state("restored")
        pilot.faults()
        result = pilot.report(args.browser)
        if args.catalog:
            result["catalog_replay"] = comparison
        if args.screenshots:
            args.screenshots.mkdir()
            for name in ("published", "update", "restored"):
                shutil.copyfile(pilot.root / f"{name}.png", args.screenshots / f"{name}.png")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
