"""Evaluate rc10 on the independent v11 cohort, paired with the previous release."""

import importlib.util
import re
from pathlib import Path
import sys

BASELINE, RELEASE = "rc9", "rc10"


def harness():
    # Don't mutate the published v5-v10 judges or global imports. The worker
    # invokes this script too, so both sides see exactly the same cohort.
    spec = importlib.util.spec_from_file_location("context_cohort", Path(__file__).with_name("holdout.py"))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.__file__, runner.__doc__ = __file__, __doc__
    runner.VERSION, runner.PREVIOUS = "v11", "v10"
    runner.PRIORS = tuple(f"v{i}" for i in range(2, 11))
    runner.CURRENT = "acceptance-" + runner.VERSION
    runner.PUBLIC = "acceptance-" + runner.PREVIOUS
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
