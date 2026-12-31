"""Run the final sealed cohort with the same judges used for v5 and v6."""

import importlib.util
from pathlib import Path
import sys

ROUND = 7
RELEASE = "rc6"


def harness():
    # The original judges and entry points are in old freeze manifests.
    # Configure a private copy so replay of older evidence stays possible.
    spec = importlib.util.spec_from_file_location("sealed_round", Path(__file__).with_name("holdout.py"))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.__file__ = __file__  # isolated subprocesses must inherit this batch, too
    runner.VERSION = f"v{ROUND}"
    runner.PRIORS = tuple(f"v{i}" for i in range(2, ROUND))
    runner.PREVIOUS = runner.PRIORS[-1]
    runner.CURRENT = "acceptance-" + runner.VERSION
    runner.PUBLIC = "acceptance-" + runner.PREVIOUS
    runner.__doc__ = __doc__
    return runner


def render(app):
    view = app.module("render_v3_review")
    view.CANDIDATES[app.CURRENT] = RELEASE
    folder = view.REPORTS / app.VERSION
    source = view.load(folder / "acceptance-first.json", suite=app.CURRENT)
    with (folder / "index.html").open("x", encoding="utf-8") as output:
        output.write(view.render(source, app.CURRENT))
    print("Rendered", len(source["cases"]), "paired cases")


if __name__ == "__main__":
    app = harness()
    if sys.argv[1:] == ["render"]:
        render(app)
    else:
        raise SystemExit(app.main())
