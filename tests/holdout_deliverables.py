"""Evaluate rc11 on the independent v12 cohort, paired with the previous release."""

from contextlib import closing
import importlib.util
import re
from pathlib import Path
import sys

BASELINE, RELEASE = "rc10", "rc11"


def session_driver(driver, instructions):
    """Apply one client policy for every group. The judge and original cases stay unchanged."""
    def factory(*args):
        run = driver(*args)

        def attempt(case):
            # The frozen driver passes context to thread/start, never to turn/start.
            return run(dict(case, context=instructions(case.get("context", ""))))
        return attempt
    return factory


def fresh_driver(driver, client_type):
    """One desktop process per first attempt. Keep the same warm router and journal."""
    def factory(initial, *args):
        executable = initial.process.args[0]  # the desktop binary validated by the frozen harness
        first = True

        def attempt(case):
            nonlocal first
            if first:
                # The caller owns the initial connection and closes it in its finally.
                first = False
                return driver(initial, *args)(case)
            with closing(client_type(executable)) as client:
                return driver(client, *args)(case)
        return attempt
    return factory


def harness():
    # Don't mutate the published v5-v11 judges or global imports. The worker
    # invokes this script too, so both sides see exactly the same cohort.
    spec = importlib.util.spec_from_file_location("deliverables_cohort", Path(__file__).with_name("holdout.py"))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.__file__, runner.__doc__ = __file__, __doc__
    runner.VERSION, runner.PREVIOUS = "v12", "v11"
    runner.PRIORS = tuple(f"v{i}" for i in range(2, 12))
    runner.CURRENT = "acceptance-" + runner.VERSION
    runner.PUBLIC = "acceptance-" + runner.PREVIOUS
    desktop = runner.desktop

    def isolated():
        judge = desktop()
        scoped = session_driver(judge.driver, judge.v2.bridge.session_instructions)
        judge.driver = fresh_driver(scoped, judge.v2.Client)
        return judge
    runner.desktop = isolated
    return runner


def page(view, suite, data):
    view.CANDIDATES[suite] = RELEASE
    # The old renderer calls the baseline "rc1". Update only the labels,
    # never the serialized private IDs, labels, answers or user questions.
    head, marker, rest = view.render(data, suite).partition('<script type="application/json" id="evidence">')
    payload, closing, tail = rest.partition("</script>")
    if not marker or not closing:
        raise ValueError("missing review payload")
    return re.sub(r"rc1(?!\d)", BASELINE, head) + marker + payload + closing + re.sub(r"rc1(?!\d)", BASELINE, tail)


if __name__ == "__main__":
    app = harness()
    if sys.argv[1:] == ["render"]:
        view = app.module("render_v3_review")
        view.CANDIDATES[app.CURRENT] = RELEASE
        folder = view.REPORTS / app.VERSION
        source = view.load(folder / "acceptance-first.json", suite=app.CURRENT)
        html = page(view, app.CURRENT, source)
        with (folder / "index.html").open("x", encoding="utf-8") as output:
            output.write(html)
        print("Rendered", len(source["cases"]), "paired cases")
    else:
        raise SystemExit(app.main())
