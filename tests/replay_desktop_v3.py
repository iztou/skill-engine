"""Opt-in desktop v3 first run. Use --smoke for the independent two-guide probe.

--checkout locates the two already trusted commands. The service and judge come
from this checkout. Use a private, new --out folder every time. Resume an
archived infrastructure interruption with --continue-from PREVIOUS --out NEW.
Only report.json is public. Review final replies privately against 'verify'.
"""

import argparse
from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(ROOT)]

import replay_desktop_v2 as v2


SIZES = dict(single=6, choice=6, multi=6, none=9, blocked=9)
CONTROL = {"none", "blocked"}
MINIMUM = dict(positive_min=16, choice_min=5, multi_min=5, clean_controls=6)


def write(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def batch():
    path = HERE / "desktop_v3_cases.json"
    pin = path.with_suffix(".sha256").read_text(encoding="ascii")
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    if not re.fullmatch(digest + r"(?: [ *]desktop_v3_cases\.json)?\n?", pin) or digest == v2.DIGEST:
        raise ValueError("invalid desktop digest")
    cases = json.loads(data)
    if not isinstance(cases, list) or Counter(c["group"] for c in cases) != SIZES:
        raise ValueError("invalid desktop distribution")
    ids, prompts = set(), set()
    for case in cases:
        key, kind, targets = case["id"], case["group"], case["targets"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) or key.lower() in {"report", "probe"}:
            raise ValueError("invalid case ID")
        ids.add(key.casefold())
        prompts.add(case["query"].strip().casefold())
        if not case["query"].strip() or not case["verify"].strip():
            raise ValueError("missing task or rubric")
        if bool(case.get("disabled")) != (kind == "blocked"):
            raise ValueError("missing or unexpected overlay")
        if (kind == "choice" and not case.get("context")) or (
            "context" in case and (kind not in {"choice", "multi"} or not case["context"].strip())
        ):
            raise ValueError("invalid business context")
        pairs = {(t["skill"].strip(), t["label"].strip()) for t in targets}
        if (len(pairs) != len(targets) or any(not all(pair) for pair in pairs)
                or len(targets) != {"single": 1, "choice": 1, "multi": 2}.get(kind, 0)):
            raise ValueError("invalid targets")
    if len(ids) != len(cases) or len(prompts) != len(cases):
        raise ValueError("duplicate case")
    return digest, cases


def assess(case, raw, event):
    """Retain the v2 verdict. A contextual pair also needs two distinct model choices."""
    co = (event or {}).get("cooperation", {})
    group = case["group"]
    targets = sorted([t["skill"], t["label"]] for t in case["targets"])
    required = len(targets) if group == "choice" or group == "multi" and case.get("context") else 0
    row = dict(raw, v2_ok=raw["ok"], targets=targets, required_choices=required)
    row.update({k: co[k] for k in v2.choice_usage.FIELDS if k in co})
    groups, shown, verified, chosen, picked_groups = [], [], [], [], set()
    for g in co.get("groups", []):
        items = g["candidates"]
        options = {(i["skill"], i["label"]) for i in items}
        menu = g["decision"] == "ambiguous" and len(options) == len(items) == 2 and g["summary_bytes"] > 0
        public = dict(id=g["id"], decision=g["decision"], reason=g["reason"],
                      initial_parts=g.get("parts", []), limited=g.get("limited", False),
                      summary_bytes=g["summary_bytes"], reads=[], implementations=[])
        groups.append(public)
        for item in items:
            key = [item["skill"], item["label"]]
            shown.append(key)
            public["implementations"].append({k: item.get(k) for k in (
                "skill", "label", "implementation", "status", "verified_bytes", "returned_bytes"
            )})
            reads = item["reads"]
            public["reads"].extend({k: r[k] for k in ("part", "parts", "bytes", "state")} for r in reads)
            if item["status"] == "selected" and item["verified_bytes"]:
                verified.append(key)
                picked_groups.add(g["id"])
                if menu and any(r["state"] == "verified" and r["parts"] for r in reads):
                    chosen.append(key)
    row.update(groups=groups, shown=shown or raw.get("shown", []), delivered=sorted(verified),
               verified_choices=sorted(chosen))
    ok = bool(raw["ok"] and raw["archived"] and not raw.get("infra") and co)
    if targets:
        ok &= sorted(verified) == targets and len(picked_groups) == len(targets)
        if required:
            ok &= sorted(chosen) == targets and raw.get("actual_choices") == required
    else:
        # Count residents and summaries even if the model never chose or acknowledged them.
        row["control_delivery"] = bool(
            row["shown"] or row.get("first_bytes") or row.get("initial_bytes") or row.get("extra_bytes")
            or row.get("hook_payload") or row.get("decision") in ("select", "resident")
            or any(t.get("bytes") for t in raw.get("tools", []))
        )
        ok &= not row["control_delivery"]
    row["ok"] = ok
    return row


def driver(client, root, slot, service, runtime, folder, versions):
    """Use the frozen thread, hook and receipt protocol, including archive in its finally."""
    work = service.workspace

    def attempt(case):
        disabled = case.get("disabled")
        original = work.snapshot("codex")["rules"].get(disabled, "inherit") if disabled else None
        before = work.events.page()["total"]
        try:
            raw = v2.run_case(client, case, root, slot, service, runtime, folder, versions)
        except Exception as exc:
            path = folder / (case["id"] + ".json")
            if path.exists():
                # A recovery exception can propagate after v2 already archived and wrote the row.
                raw = json.loads(path.read_bytes())
                raw.setdefault("infra", type(exc).__name__)
            else:
                # Failure before entering the v2 try/finally (e.g. thread/start).
                raw = dict(id=case["id"], group=case["group"], status="interrupted", ok=False,
                           thread_created=bool(client.thread), archived=False, infra=type(exc).__name__)
                if client.thread:
                    signal.alarm(22)
                    try:
                        client.call("thread/archive", dict(threadId=client.thread))
                        raw["archived"] = True
                    except Exception as archive_error:
                        raw["archive_error"] = type(archive_error).__name__
                    client.thread = ""
                write(path, raw)
        finally:
            signal.alarm(0)
            if disabled:
                # v2 restores on_demand. Restore the exact isolated rule, including inheritance.
                work.change("codex", work.snapshot("codex")["revision"], changes={disabled: original})
        events = work.events.page()
        event = events["items"][0] if events["total"] == before + 1 else None
        final = client.replies[-1] if client.replies and raw.get("status") == "completed" else ""
        return dict(raw, hook_payload=bool(getattr(client, "hook_blocks", []))), event, final

    return attempt


@contextmanager
def desktop(root, folder, smoke):
    """The only entry to a real App Server. Neither CLI parsing nor grading opens a session."""
    executable = Path(os.environ.get("CODEX_APP_RUNTIME_CLI_PATH", ""))
    if not executable.is_file() or ".app/Contents/" not in str(executable):
        raise RuntimeError("desktop runtime required")
    slot = v2.bridge.create_slot(root)
    (folder / "private-slot").write_text(slot.name)
    old = signal.signal(signal.SIGALRM, v2.expired)
    try:
        with TemporaryDirectory(prefix="skill-session-") as temp:
            home = Path.home() / ".skills-manager"
            if smoke:
                from test_cooperation import library
                home = library(folder / "home", **{
                    "demo-copper": "Connection color is teal.", "demo-tin": "Connection color is red.",
                })
            with v2.isolated(root, home, slot, Path(temp).resolve(), smoke) as (service, runtime):
                versions = v2.known_targets(service)
                with closing(v2.Client(executable)) as client:
                    yield driver(client, root, slot, service, runtime, folder, versions)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def restore(previous, cases, digest):
    """Resume only an archived, intact prefix of this first run. Never retry failed turns."""
    saved = (previous / "report.json").read_bytes()
    if sha256(saved).hexdigest() != (previous / "report.sha256").read_text().strip():
        raise ValueError("altered first report")
    report = json.loads(saved)
    rows = report["results"]
    if (report["frozen"] != digest or report["mode"] != "first" or report["stop"] != "infra"
            or not 0 < len(rows) < len(cases) or (previous / "continued").exists()):
        raise ValueError("not a resumable first run")
    for case, row in zip(cases, rows):
        if (row["id"] != case["id"] or row["group"] != case["group"]
                or (row.get("thread_created", True) and not row["archived"])
                or (row["group"] == "blocked" and row.get("control_delivery"))):
            raise ValueError("invalid predecessor")
        raw = (previous / (case["id"] + ".json")).read_bytes()
        if sha256(raw).hexdigest() != row["attempt_digest"]:
            raise ValueError("altered first attempt")
    ids = (previous / "created-threads").read_text().splitlines()
    if (not all(ids) or len(set(ids)) != len(ids)
            or len(ids) != sum(r.get("thread_created", True) for r in rows)):
        raise ValueError("incomplete thread journal")
    return rows


def summarize(cases, rows, digest, smoke, stop):
    complete = len(rows) == len(cases)
    accounting = {k: sum(r.get(k, 0) for r in rows) for k in v2.choice_usage.FIELDS}
    report = dict(frozen=digest, mode="connection" if smoke else "first", stop=stop,
                  passed=dict(Counter(r["group"] for r in rows if r["ok"])), results=rows,
                  archived=sum(r["archived"] for r in rows), accounting=accounting,
                  failed_ids=[r["id"] for r in rows if not r["ok"]],
                  unattempted_ids=[r["id"] for r in cases[len(rows):]])
    if smoke:
        return dict(report, gate=dict(passed=complete and rows[0]["ok"]))
    counts = Counter()
    core, extra = [], []
    for row in rows:
        kind = row["group"]
        counts[kind] += 1
        (extra if kind in CONTROL and counts[kind] > 3 else core).append(row)
    hits = Counter(r["group"] for r in core if r["ok"])
    positive = hits["single"] + hits["choice"] + hits["multi"]
    basic = (positive >= MINIMUM["positive_min"] and hits["choice"] >= MINIMUM["choice_min"]
             and hits["multi"] >= MINIMUM["multi_min"]
             and hits["none"] + hits["blocked"] == MINIMUM["clean_controls"])
    extended = len(extra) == 12 and all(r["ok"] for r in extra)
    deliveries = [r["id"] for r in rows if r.get("control_delivery")]
    report["core"] = dict(total=len(core), positive=positive, groups=dict(hits), thresholds=MINIMUM,
                          passed=len(core) == 24 and basic, ids=[r["id"] for r in core])
    report["extended"] = dict(total=len(extra), passed=extended, ids=[r["id"] for r in extra],
                              groups=dict(Counter(r["group"] for r in extra if r["ok"])))
    report["gate"] = dict(
        passed=complete and report["archived"] == 36 and basic and extended and not deliveries,
        control_delivery_ids=deliveries, maximum_control_deliveries=0, answer_review="manual",
    )
    return report


def run(root, out, *, smoke=False, previous=None):
    if out.exists() or out.is_symlink() or (smoke and previous):
        raise ValueError("new output directory required")
    if smoke:
        digest, cases = sha256(json.dumps(v2.SMOKE, sort_keys=True).encode()).hexdigest(), [v2.SMOKE]
    else:
        digest, cases = batch()
    claim = previous / "continued" if previous else HERE / "desktop_v3_cases.first.json"
    if not smoke and claim.exists():
        raise ValueError("first run already reserved")
    rows = restore(previous, cases, digest) if previous else []
    out.mkdir(mode=0o700)
    (out / "answers").mkdir(mode=0o700)
    if previous:
        shutil.copyfile(previous / "created-threads", out / "created-threads")
        for row in rows:
            for relative in (Path(row["id"] + ".json"), Path("answers") / (row["id"] + ".json")):
                shutil.copyfile(previous / relative, out / relative)
    else:
        (out / "created-threads").touch(mode=0o600)
    stop = "complete"
    with desktop(root, out, smoke) as attempt:
        if not smoke:
            write(claim, dict(frozen=digest, attempted=len(rows)))
        for case in cases[len(rows):]:
            raw, event, final = attempt(case)
            key = case["id"]
            write(out / "answers" / (key + ".json"), dict(id=key, final=final))
            row = assess(case, raw, event)
            row["attempt_digest"] = sha256((out / (key + ".json")).read_bytes()).hexdigest()
            rows.append(row)
            if case["group"] == "blocked" and row["control_delivery"]:
                stop = "blocked_delivery"
                break
            if row.get("infra") or not row["archived"] or row["status"] != "completed":
                stop = "infra"
                break
        report = summarize(cases, rows, digest, smoke, stop)
        write(out / "report.json", report)
        with (out / "report.sha256").open("x", encoding="ascii") as stream:
            print(sha256((out / "report.json").read_bytes()).hexdigest(), file=stream)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--continue-from", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        report = run(args.checkout.resolve(), args.out, smoke=args.smoke, previous=args.continue_from)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError) as exc:
        parser.error(f"{type(exc).__name__} during desktop setup or evidence checks. Inspect the private journal.")
    print(report["stop"], "archived", report["archived"], "passed", report["passed"],
          "gate", "PASS" if report["gate"]["passed"] else "FAIL")
    return int(not report["gate"]["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
