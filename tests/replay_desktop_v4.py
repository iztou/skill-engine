"""Opt-in desktop v4 first run with the frozen v3 driver and judge.

Use --smoke for the independent probe. Resume an archived interruption with
--continue-from PREVIOUS and a new private --out directory. Only report.json
is public. Review final replies privately against the rubric.
"""

import importlib.util
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# The frozen v2 driver imports the engine from this checkout. A caller using
# importlib under -I should not have to alter its own module search path.
sys.path[:0] = [str(HERE), str(ROOT)]
try:
    import quality_v4
    spec = importlib.util.spec_from_file_location("replay_desktop_v3", HERE / "replay_desktop_v3.py")
    v3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v3)
finally:
    if __name__ != "__main__":
        del sys.path[:2]


class _Files:
    """Translate the two paths hardcoded in v3, in a private module instance only."""

    def __truediv__(self, name):
        if name == "desktop_v3_cases.first.json":
            return HERE / "desktop_v4_cases.first.json"
        if name == "desktop_v3_cases.json":
            return _Cases()
        raise ValueError("unexpected desktop input")


class _Cases:
    """Pass the original bytes and an independently validated bare digest to v3."""

    def read_bytes(self):
        return (HERE / "desktop_v4_cases.json").read_bytes()

    def with_suffix(self, suffix):
        if suffix != ".sha256":
            raise ValueError("unexpected pin")
        return _Pin()


class _Pin:
    def read_text(self, encoding):
        return quality_v4.pin(HERE / "desktop_v4_cases.json")


v3.HERE = _Files()
v3.__doc__ = __doc__
v2, SIZES, MINIMUM, CONTROL = v3.v2, v3.SIZES, v3.MINIMUM, v3.CONTROL
assess, driver, desktop = v3.assess, v3.driver, v3.desktop
write, restore, summarize = v3.write, v3.restore, v3.summarize
_validate = v3.batch
_replay = v3.run


def batch():
    digest, cases = _validate()
    quality_v4.reject_reuse(digest, cases, [HERE / "desktop_v3_cases.json"])
    return digest, cases


def run(root, out, *, smoke=False, previous=None):
    if quality_v4.reserved_output(out, HERE):
        raise ValueError("reserved desktop output")
    return _replay(root, out, smoke=smoke, previous=previous)


def _session(root, folder, smoke):
    # Keep the real session boundary replaceable in synthetic tests.
    return desktop(root, folder, smoke)


v3.batch, v3.desktop, v3.run = batch, _session, run
main = v3.main


if __name__ == "__main__":
    raise SystemExit(main())
