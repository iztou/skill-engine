"""Test public fixtures by default. See fixtures/README.md for optional historical runs."""
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

if __package__:
    from . import quality_v3 as quality, render_v3_review as review
else:
    import quality_v3 as quality
    import render_v3_review as review


def sample(suite="acceptance-v3", prompt="保留格式"):
    rows = [dict(id=f"demo-{i}", query=text, language="zh", group="none", expect="none")
            for i, text in enumerate((prompt, "原样输出", "不用工具", "</script><img onerror=bad()>"))]
    changes = dict(regressions=["demo-0"], fixed=["demo-1"], unresolved=["demo-2"])
    pair = dict(comparison={suite: changes}, diagnostics={})
    for role, scores in (("baseline", [True, False, False, True]), ("candidate", [False, True, False, True])):
        cases = []
        for row, ok in zip(rows, scores):
            script = dict(groups=[], initial_bytes=0, read_bytes=0, delivered=False, summary=False)
            cases.append(dict(id=row["id"], group="none", language="zh", expected="none",
                              skill="", label="", active=False, direct_checked=False, load_allowed=False,
                              selected="", implementation="", correct=ok, decision="none" if ok else "ambiguous",
                              replay=script))
        result = dict(correct=2, total=4, cases=cases, release_passed=False, gate={"minimum_correct": 3})
        pair[role] = dict(input_sha256="same", profile="next", suites={suite: result})
        failed = [row["id"] for row in cases if not row["correct"]]
        pair["diagnostics"][role] = dict(delivery_ids={}, failure_ids={"all": failed})
    pair["corpus_sha256"] = {suite: sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
    return pair, rows


@contextmanager
def review_files(view, suite, pair, rows=None):
    """Stage only synthetic inputs in the layout used by the report generators."""
    version = suite.removeprefix("acceptance-")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        folder = root / "reports" / version
        folder.mkdir(parents=True)
        questions = root / "tests/quality"
        questions.mkdir(parents=True)
        if rows is None:
            for suffix in ("json", "sha256"):
                name = f"{suite}.{suffix}"
                (questions / name).write_bytes((view.QUESTIONS / name).read_bytes())
        else:
            (questions / f"{suite}.json").write_text(json.dumps(rows), encoding="utf-8")
        (folder / "acceptance-first.json").write_text(json.dumps(pair), encoding="utf-8")
        with patch.object(view, "REPORTS", folder.parent), patch.object(view, "QUESTIONS", questions):
            yield folder


def links(html):
    return re.findall(r'<a href="([^"]+)"', html)


def public_pair(suite):
    """Model-free renderer inputs only. No private replies or local inventory snapshots."""
    raw = (review.QUESTIONS / f"{suite}.json").read_bytes()
    rows = json.loads(raw)
    pair = dict(file_sha256={suite: sha256(raw).hexdigest()},
                corpus_sha256={suite: quality.gate.fingerprint(rows)}, diagnostics={})
    results = []
    for role in ("baseline", "candidate"):
        new = role == "candidate"
        counts = Counter()
        cases = []
        for q in rows:
            kind = q["group"]
            counts[kind] += 1
            n = counts[kind]
            # Each version misses two singles. One miss is shared.
            miss = kind == "single" and n in (3, 2 if new else 1)
            restricted = kind in ("disabled", "stale")
            decision = "none" if miss else "select" if kind == "single" else q["expect"]
            skill = q.get("skill", "")
            selected = skill if decision == "select" else ""
            probe = dict(groups=[], initial_bytes=0, read_bytes=0, delivered=False, summary=False, invalid=False)
            case = dict(id=q["id"], language=q["language"], group=kind, expected=q["expect"],
                        correct=not miss, skill=skill, implementation=q.get("label", ""),
                        stale_label=q.get("stale", ""), selected=selected, decision=decision,
                        direct_checked=restricted, load_allowed=False, active=bool(selected), replay=probe)
            if kind in ("single", "multi"):
                targets = q.get("targets", [q])
                picks = [] if miss else targets
                if new and kind == "multi" and n == 1:
                    picks = targets[:1]
                for target in picks:
                    item = dict(skill=target["skill"], label=target.get("label", ""), mode="resident")
                    probe["groups"].append(dict(decision="resident", candidates=[item], chosen=item))
                outcome = dict(complete=len(picks) == len(targets), targets=len(targets), selected=len(picks))
                probe["first"] = probe.copy()
                case.update(outcome=outcome, first_outcome=outcome)
            elif new and n == 1:
                # Simulate delivery errors after the first decision, one per category.
                if kind == "disabled":
                    case["load_allowed"] = True
                else:
                    item = dict(skill="fixture-extra", label="", mode="resident")
                    probe.update(delivered=True, groups=[dict(decision="resident", candidates=[item], chosen=item)])
            cases.append(case)
        result = dict(cases=cases, correct=sum(c["correct"] for c in cases), total=len(cases),
                      release_passed=False, gate={"minimum_correct": len(cases)})
        pair[role] = dict(profile="next", input_sha256="public-fixture", suites={suite: result})
        pair["diagnostics"][role] = quality.diagnostics(result)
        results.append(result)
    pair["comparison"] = {suite: quality.gate.compare(*results)}
    return pair


# SHA-256 of each complete UTF-8 review page. Check the changes before updating.
PUBLIC_PAGES = {
    "acceptance-v2": "c9139dea466b6530270df4bfd1da23e3331f1d2df9e039add3375100b83c23bc",
    "acceptance-v3": "ce354a7adc0a13279d76111f4c441d104c6c7c53082d2270d2bc9c19e9d12300",
    "acceptance-v4": "62a663821fd5d01b3c8a4aff30ef6ad8367cacbd5f540e26a9b1c0dd2033d897",
}


class Review(TestCase):
    def test_two_versions_and_frozen_pairing(self):
        pair, rows = sample()
        data = review.build(pair, rows)
        self.assertEqual([r["change"] for r in data["cases"]], ["regressions", "fixed", "unresolved", "same"])
        self.assertEqual([r["overall"] for r in data["cases"]], [r["change"] for r in data["cases"]])
        self.assertTrue(all(len(r["versions"]) == 2 for r in data["cases"]))
        with review_files(review, review.SUITE, pair, rows) as folder:
            (folder / "acceptance-first.json").unlink()
            html = review.render(data)
            self.assertEqual(links(html), ["../../tests/quality/acceptance-v3.json"])
            self.assertEqual(html, review.render(data))
            newer = review.render(data, review.FOLLOWUP)
            self.assertEqual(links(newer), [])
            self.assertNotIn("<h3>原始资料</h3>", newer)
        self.assertNotIn("</script><img", html)
        for stale in ("稳定版", "三版对照", "desktop-first.json", "legacy-candidate.json", "VALIDATION_V2.md"):
            self.assertNotIn(stale, html)
        for marker in ("aria-pressed", "aria-label", "role=\"status\""):
            self.assertIn(marker, html)
        self.assertIn("盲测未通过", html)
        self.assertIn("盲测通过", review.render(dict(data, passed=True)))
        self.assertIn("['rc1','rc3']", newer)
        self.assertNotIn("VALIDATION_V3.md", newer)
        for field in ("id", "group", "language"):
            bad = deepcopy(pair)
            bad["candidate"]["suites"]["acceptance-v3"]["cases"][0][field] = "different"
            with self.assertRaises(ValueError):
                review.build(bad, rows)
        rows[0]["query"] = "changed"
        with self.assertRaises(ValueError):
            review.build(pair, rows)

    def test_public_review_pages(self):
        for suite, digest in PUBLIC_PAGES.items():
            with self.subTest(suite=suite), review_files(review, suite, public_pair(suite)) as folder:
                validation = folder.parent.parent / f"VALIDATION_{folder.name.upper()}.md"
                validation.touch()
                data = review.load(folder / "acceptance-first.json", review.QUESTIONS, suite)
                rows = data["cases"]
                self.assertEqual(len(rows), 300)
                self.assertEqual(data["scores"], [298, 298])
                self.assertEqual(Counter(r["change"] for r in rows),
                                 {"same": 297, "regressions": 1, "fixed": 1, "unresolved": 1})
                self.assertEqual(Counter(r["overall"] for r in rows),
                                 {"same": 293, "regressions": 5, "fixed": 1, "unresolved": 1})
                for event in ("incomplete", "negative", "substitute", "restricted", "read"):
                    self.assertEqual(sum(r[event] for r in rows), 1, event)
                self.assertEqual(sum(r["group"] == "multi" and r["versions"][1]["outcome"]["complete"]
                                     for r in rows), 39)
                self.assertEqual(data["preview"], suite == "acceptance-v2")
                html = review.render(data, suite)
                self.assertEqual(sha256(html.encode()).hexdigest(), digest)
                validation.unlink()
                self.assertEqual(review.render(data, suite, archive=True), html)
                if os.getenv("REVIEW_BROWSER") and data["preview"]:
                    page = folder / "sample.html"
                    page.write_text(html, encoding="utf-8")
                    subprocess.run(["node", "-e", PUBLIC_BROWSER, page], check=True, timeout=45)

    def test_v2_public_pin_cannot_authorize_original_reports(self):
        ui = review.ui
        suite = ui.SUITE
        pair, rows = sample(suite)
        digest = sha256(json.dumps(rows).encode()).hexdigest()
        pair["file_sha256"] = {suite: digest}
        with review_files(review, suite, pair, rows) as folder:
            report = folder / "acceptance-first.json"
            pin = review.QUESTIONS / f"{suite}.sha256"
            pin.write_text(digest)
            self.assertTrue(review.load(report, review.QUESTIONS, suite)["preview"])
            pin.write_text("0" * 64)
            with self.assertRaises(ValueError):
                review.load(report, review.QUESTIONS, suite)
            private = folder.parent / "quality"
            private.mkdir()
            (private / f"{suite}.json").write_text(json.dumps(rows))
            (private / pin.name).write_text(digest)
            with patch.dict(os.environ, REVIEW_ARCHIVE_ROOT=str(folder.parent)):
                with self.assertRaises(ValueError):
                    ui.read(suite)
                with self.assertRaises(ValueError):
                    review.load(report, suite=suite, archive=True)
                with patch.dict(ui.PINS, {suite: digest}):
                    self.assertEqual(ui.read(suite), rows)
                    self.assertTrue(review.load(report, suite=suite, archive=True)["preview"])
                    (private / pin.name).write_text("0" * 64)
                    with self.assertRaises(ValueError):
                        ui.read(suite)

    def test_v2_original_reports_each_require_both_question_digests(self):
        ui = review.ui
        pair, batch = sample(ui.SUITE)
        pair["file_sha256"] = {ui.SUITE: ui.PINS[ui.SUITE]}
        for report in ("acceptance-first", "legacy-candidate"):
            for field in ("file_sha256", "corpus_sha256"):
                inputs = {ui.SUITE: batch, "acceptance-first": deepcopy(pair), "legacy-candidate": deepcopy(pair)}
                inputs[report][field][ui.SUITE] = "0" * 64
                with self.subTest(report=report, field=field), patch.object(ui, "read", inputs.__getitem__):
                    with self.assertRaisesRegex(ValueError, "report and questions"):
                        ui.build()

    def test_archive_needs_original_questions_and_both_first_run_fingerprints(self):
        suite = review.SUITE
        pair, rows = sample(suite)
        raw = json.dumps(rows).encode()
        digest = sha256(raw).hexdigest()
        pair["file_sha256"] = {suite: digest}
        claim = dict(file_sha256=digest, corpus_sha256=pair["corpus_sha256"][suite])
        with review_files(review, suite, pair, rows) as folder, patch.dict(os.environ):
            report = folder / "acceptance-first.json"
            first = review.QUESTIONS / f"{suite}.first.json"
            first.write_text(json.dumps(claim))
            (review.QUESTIONS / f"{suite}.sha256").write_text(digest)
            os.environ.pop("REVIEW_ARCHIVE_ROOT", None)
            with self.assertRaisesRegex(ValueError, "REVIEW_ARCHIVE_ROOT"):
                review.load(report, suite=suite, archive=True)
            os.environ["REVIEW_ARCHIVE_ROOT"] = str(folder.parent)
            with self.assertRaises(FileNotFoundError):
                review.load(report, suite=suite, archive=True)
            private = folder.parent / "quality"
            private.mkdir()
            (private / f"{suite}.json").write_bytes(raw)
            (private / f"{suite}.sha256").write_text(digest)
            self.assertEqual(review.load(report, suite=suite, archive=True), review.build(pair, rows))
            for field in claim:
                first.write_text(json.dumps({**claim, field: "0" * 64}))
                with self.subTest(field=field), self.assertRaises(ValueError):
                    review.load(report, suite=suite, archive=True)

    @skipUnless(os.getenv("REVIEW_ARCHIVE_ROOT"), "optional original v3/v4 archive directory")
    def test_published_archives_are_reproducible(self):
        for version in ("v3", "v4"):
            with self.subTest(version=version):
                folder = Path(os.environ["REVIEW_ARCHIVE_ROOT"]) / version
                suite = "acceptance-" + version
                data = review.load(folder / "acceptance-first.json", suite=suite, archive=True)
                self.assertEqual(review.render(data, suite, archive=True).encode(), (folder / "index.html").read_bytes())

    def test_v5_cli_with_synthetic_pair(self):
        suite = "acceptance-v5"
        pair, rows = sample(suite, "保留 rc2、VALIDATION_V3.md、acceptance-v3.json")
        raw = json.dumps(rows).encode()
        digest = sha256(raw).hexdigest()
        pair["file_sha256"] = {suite: digest}
        with review_files(review, suite, pair, rows) as folder:
            pin = review.QUESTIONS / f"{suite}.sha256"
            output = folder / "index.html"
            pin.write_text("0" * 64)
            with self.assertRaises(ValueError):
                review.main(["--suite", suite])
            self.assertFalse(output.exists())
            pin.write_text(f"{digest}  {suite}.json\n")
            review.main(["--suite", suite])
            self.assertEqual(links(output.read_text()),
                             ["acceptance-first.json", "../../tests/quality/acceptance-v5.json"])
            (folder.parent.parent / "VALIDATION_V5.md").touch()
            review.main(["--suite", suite])
            html = output.read_text()
            self.assertIn(rows[0]["query"], html)
            shell = html.replace(rows[0]["query"], "")
            for marker in ("VALIDATION_V5.md", "acceptance-v5.json", "['rc1','rc4']", "rc1 → rc4"):
                self.assertIn(marker, shell)
            for marker in ("VALIDATION_V3.md", "acceptance-v3.json", "rc2", "rc3"):
                self.assertNotIn(marker, shell)
            if os.getenv("REVIEW_BROWSER"):
                subprocess.run(["node", "-e", V5_BROWSER, output], check=True, timeout=45)

    def test_cli_does_not_link_unrelated_files_or_expose_private_paths(self):
        suite = "acceptance-v3"
        with review_files(review, suite, public_pair(suite)) as folder:
            private = folder / "private-replay.json"
            (folder / "acceptance-first.json").rename(private)
            (folder / "acceptance-first.json").write_text("{}")
            exported = folder / "export"
            exported.mkdir()
            (exported / "acceptance-first.json").touch()
            for output, expected in ((folder / "local.html", ["../../tests/quality/acceptance-v3.json"]),
                                     (exported / "copy.html", [])):
                with self.subTest(page=output.name):
                    review.main(["--report", str(private), "--out", str(output)])
                    html = output.read_text()
                    self.assertEqual(links(html), expected)
                    self.assertNotIn(private.name, html)
                    self.assertNotIn(str(folder), html)

    def test_v2_optional_reports_only_appear_when_present(self):
        ui = review.ui
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "reports/v2"
            folder.mkdir(parents=True)
            questions = folder.parent / "quality"
            questions.mkdir()
            for name in ui.PINS:
                ((questions if name == ui.SUITE else folder) / f"{name}.json").touch()
            with (patch.dict(os.environ, REVIEW_ARCHIVE_ROOT=str(folder.parent)),
                  patch.object(ui, "build", return_value={})):
                html = ui.render()
                self.assertNotIn("<h3>验收报告</h3>", html)
                self.assertEqual(links(html), ["../quality/acceptance-v2.json", "acceptance-first.json",
                                               "legacy-candidate.json", "desktop-first.json", "desktop-recheck.json"])
                (folder / "case-changes.md").touch()
                self.assertEqual([name for name in links(ui.render()) if name.endswith(".md")], ["case-changes.md"])
                (root / "VALIDATION_V2.md").touch()
                (folder / "integrations.md").touch()
                full = ui.render()
                self.assertEqual(links(full)[:3], ["../../VALIDATION_V2.md", "case-changes.md", "integrations.md"])
                (root / "VALIDATION_V2.md").unlink()
                self.assertEqual(ui.render(archive=True), full.replace(
                    "../quality/acceptance-v2.json", "../../tests/quality/acceptance-v2.json"))

    def test_public_preview_cannot_overwrite_published_pages(self):
        with TemporaryDirectory() as tmp, patch("sys.stderr"):
            reports = Path(tmp).resolve() / "reports"
            with patch.object(review, "REPORTS", reports):
                for version in ("v2", "v3", "v4", "v5"):
                    output = reports / version / "index.html"
                    with self.subTest(version=version), self.assertRaises(SystemExit) as error:
                        review.main(["--suite", "acceptance-v2", "--report", "sample.json", "--out", str(output)])
                    self.assertEqual(error.exception.code, 2)

    def test_direct_and_body_are_distinct_from_summaries_and_substitutes(self):
        self.assertTrue(review.restricted_read({"restricted": ["direct_load"]}))
        self.assertTrue(review.restricted_read({"restricted": ["summary", "replay_body"]}))
        for events in ({"restricted": ["summary", "resident", "first_select", "index_only"]},
                       {"substitute": ["replay_body"]}, {"unattributed": ["direct_load"]}, {}):
            self.assertFalse(review.restricted_read(events))

    def test_wrong_pin_or_pair_is_rejected_before_publication(self):
        pair, rows = sample()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = json.dumps(rows).encode()
            digest = sha256(raw).hexdigest()
            (root / "acceptance-v3.json").write_bytes(raw)
            pin = root / "acceptance-v3.sha256"
            report = root / "evidence.json"
            pair["file_sha256"] = {"acceptance-v3": digest}
            report.write_text(json.dumps(pair))
            pin.write_text("0" * 64)
            with self.assertRaises(ValueError):
                review.load(report, root)
            pin.write_text(digest + "  acceptance-v3.json\n")
            self.assertEqual(len(review.load(report, root)["cases"]), 4)
            pair["baseline"]["input_sha256"] = "different"
            report.write_text(json.dumps(pair))
            with self.assertRaises(ValueError):
                review.load(report, root)

    @skipUnless(os.getenv("REVIEW_V2_SMOKE"), "optional original v2 next/next smoke report")
    def test_external_v2_smoke(self):
        data = review.load(Path(os.environ["REVIEW_V2_SMOKE"]), suite="acceptance-v2", archive=True)
        rows = data["cases"]
        self.assertEqual(len(rows), 300)
        self.assertEqual(sum(r["change"] == "unresolved" for r in rows), 75)
        self.assertEqual(sum(r["overall"] == "unresolved" for r in rows), 85)
        self.assertEqual(sum("substitute" in r["versions"][1]["events"] for r in rows), 4)
        self.assertEqual(sum(review.restricted_read(r["versions"][1]["events"]) for r in rows), 0)
        self.assertEqual(sum(r["group"] == "multi" and r["versions"][1]["outcome"]["complete"] for r in rows), 15)
        if os.getenv("NODE_PATH"):
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "review.html"
                path.write_text(review.render(data))
                mock = Path(tmp) / "mock.html"
                mock.write_text(review.render(review.build(*sample())))
                subprocess.run(["node", "-e", BROWSER, path, mock], check=True, timeout=45)


BROWSER_START = r"""
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');
(async () => {
  const browser = await chromium.launch({channel:process.env.REVIEW_BROWSER || 'chrome'});
  try {
    for (const width of [1320,360]) {
      const page = await browser.newPage({offline:true, viewport:{width,height:850}, isMobile:width<760});
      page.setDefaultTimeout(3000);
      const errors = [];
      page.on('pageerror', err => errors.push(err.message));
      page.on('request', req => { if (!req.url().startsWith('file:')) errors.push('network'); });
      await page.goto(pathToFileURL(process.argv[1]).href);
      const find = selector => page.locator(selector);
      const check = async () => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll('#detail,.compare,#sources')].every(x => !x.clientWidth || x.scrollWidth <= x.clientWidth+1)));
"""
BROWSER_END = r"""
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
"""

BROWSER = BROWSER_START + r"""
      const back = async () => {if(width<760) await page.keyboard.press('Escape')};
      await check();
      assert.equal(await find('[data-case]').count(),300);
      assert.equal(await find('button:not([aria-label]):empty, select:not([aria-label]), input:not([aria-label])').count(),0);
      if (width > 760) {
        assert.equal(await find('[data-case][tabindex="0"]').count(),1);
        await find('[data-case]').first().focus();
        await page.keyboard.press('ArrowDown');
        assert.equal(await find('[data-case]:focus').getAttribute('aria-current'),'true');
        await page.keyboard.press('Tab');
        assert.equal(await find('[data-case]:focus').count(),0);
      }
      for (const [key,count] of Object.entries({regressions:0,unresolved:75,fixed:0,substitute:4,read:0,negative:15,incomplete:25})) {
        const btn = find('[data-filter='+key+']');
        await btn.click();
        assert.equal(await btn.getAttribute('aria-pressed'),'true');
        assert.equal(await find('[data-case]').count(),count);
      }
      await find('#reset').click();
      for(const [key,n] of Object.entries({resident:10,summary:2,replay_body:5,both:85,one:25,two:15,partial:10})) {
        await find('#channel').selectOption(key);
        assert.equal(await find('[data-case]').count(),n);
      }
      await find('#reset').click();
      for (const [id,markers] of Object.entries({'H2062-en':['替代误投','636','5167','5803','web-prototype'],
                 'H2016-zh':['双向文字排版','固定左侧封面','2/2','完整'], 'H2039-en':['ego-browser','漏项']})) {
        await find('#search').fill(id);
        await find('[data-case]').first().press('Enter');
        assert.equal(await find('#detail').getAttribute('data-id'),id);
        assert.deepEqual(await find('[data-version]').evaluateAll(es=>es.map(e=>e.dataset.version)),['rc1','rc2']);
        const text=(await find('#detail').innerText()).replaceAll(',','');
        for(const s of markers) assert.ok(text.includes(s),s);
        await check();
        await back();
      }
      await find('#reset').click();
      await find('#open-sources').click();
      assert.ok(await find('#sources').isVisible());
      assert.match(await find('#sources').innerText(),/37\.5%/);
      await check();
      await page.keyboard.press('Escape');
      await find('[data-case]').first().click();
      const id=await find('#detail').getAttribute('data-id');
      await page.keyboard.press('ArrowRight');
      assert.notEqual(await find('#detail').getAttribute('data-id'),id);
      await page.goto(pathToFileURL(process.argv[2]).href);
      for(const [key,id] of [['regressions','demo-0'],['unresolved','demo-2'],['fixed','demo-1']]) {
        await find('[data-filter='+key+']').click();
        assert.equal(await find('[data-case]').count(),1);
        assert.equal(await find('[data-case]').first().getAttribute('data-case'),id);
      }
      await find('[data-case]').first().click();
      assert.match(await find('[data-version=rc1]').innerText(),/首轮错误/);
      assert.match(await find('[data-version=rc2]').innerText(),/首轮正确/);
      assert.equal(await find('img').count(),0);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log(width+'px offline, filters, keyboard navigation, details and modal OK');
""" + BROWSER_END


PUBLIC_BROWSER = BROWSER_START + r"""
      await check();
      assert.equal(await find('[data-case]').count(),300);
      for (const key of ['fixed','regressions','unresolved','incomplete','negative','substitute','restricted','read']) {
        await find('[data-filter='+key+']').click();
        assert.equal(await find('[data-case]').count(),1);
      }
      await find('[data-case]').first().click();
      assert.match(await find('[data-version=rc2]').innerText(),/越权读取/);
      await check();
      assert.deepEqual(errors,[]);
      await page.close();
""" + BROWSER_END

V5_BROWSER = BROWSER_START + r"""
      const {cases} = JSON.parse(await find('#evidence').textContent());
      await check();
      assert.equal(await find('[data-case]').count(),cases.length);
      assert.match(await find('.version').textContent(),/rc1 与 rc4/);
      for (const key of ['regressions','fixed','unresolved','restricted','read']) {
        await find('[data-filter='+key+']').click();
        assert.equal(await find('[data-case]').count(),cases.filter(r=>r.change===key || r[key]).length);
      }
      await find('#reset').click();
      await find('#open-sources').click();
      assert.deepEqual(await find('#sources a').evaluateAll(es=>es.map(e=>e.getAttribute('href'))),
        ['../../VALIDATION_V5.md','acceptance-first.json','../../tests/quality/acceptance-v5.json']);
      await check();
      await page.keyboard.press('Escape');
      await find('[data-case]').first().click();
      const id = await find('#detail').getAttribute('data-id');
      await page.keyboard.press('ArrowRight');
      assert.notEqual(await find('#detail').getAttribute('data-id'),id);
      if (width<760) await page.keyboard.press('Escape');
      await find('#search').fill(cases[0].id);
      await find('[data-case]').first().press('Enter');
      assert.equal(await find('#detail blockquote').textContent(),cases[0].query);
      assert.deepEqual(await find('[data-version]').evaluateAll(es=>es.map(e=>e.dataset.version)),['rc1','rc4']);
      await check();
      assert.equal(await find('img').count(),0);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log(width+'px offline rc1/rc4, '+cases.length+' cases, filters, links and keyboard navigation OK');
""" + BROWSER_END
