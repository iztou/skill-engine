"""Evaluate rc14 against rc13 with the same desktop client and fixed first-attempt judge."""
import importlib.util
from pathlib import Path
import sys

BASELINE, RELEASE = "rc13", "rc14"


def previous():
    spec = importlib.util.spec_from_file_location("previous_release", Path(__file__).with_name("holdout_deliverables.py"))
    prior = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prior)
    return prior


def harness():
    runner = previous().harness()
    runner.__file__, runner.__doc__ = __file__, __doc__
    runner.PRIORS += (runner.VERSION, "v13", "v14")
    runner.PREVIOUS, runner.VERSION = "v14", "v15"
    # v14 is preserved as an independent study. Reuse only the earlier public controls.
    runner.PUBLIC, runner.CURRENT = "acceptance-v13", "acceptance-" + runner.VERSION
    return runner


def page(view, suite, data):
    prior = previous()
    prior.BASELINE, prior.RELEASE = BASELINE, RELEASE
    return prior.page(view, suite, data)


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
