"""v6 sealed evaluation, offline verification and local report, using the unchanged v5 evaluators."""

import importlib.util
from pathlib import Path
import sys


def harness():
    # Load a private instance so running v6 never changes the v5 module used by other callers.
    spec = importlib.util.spec_from_file_location("sealed_v6", Path(__file__).with_name("holdout.py"))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.__file__ = __file__  # dispatch each isolated worker through the same fixed suite binding
    runner.VERSION, runner.PREVIOUS = "v6", "v5"
    runner.CURRENT, runner.PUBLIC = "acceptance-v6", "acceptance-v5"
    runner.PRIORS = ("v2", "v3", "v4", "v5")
    runner.__doc__ = __doc__
    return runner


def render(runner):
    view = runner.module("render_v3_review")
    view.CANDIDATES[runner.CURRENT] = "rc5"
    folder = view.REPORTS / runner.VERSION
    source = view.load(folder / "acceptance-first.json", suite=runner.CURRENT)
    with (folder / "index.html").open("x", encoding="utf-8") as output:
        output.write(view.render(source, runner.CURRENT))
    print("Rendered", len(source["cases"]), "paired cases")


if __name__ == "__main__":
    app = harness()
    if sys.argv[1:] == ["render"]:
        render(app)
    else:
        raise SystemExit(app.main())
