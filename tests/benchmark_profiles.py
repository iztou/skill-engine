"""Paired desktop engine benchmark. No live sessions, agents, services, or real model completions."""

import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))  # The same public evaluator in both -I workers.
import quality_eval

ARMS = ("baseline", "cooperative")
COUNTERS = (
    "initial_bytes", "summary_bytes", "initial_body_bytes", "initial_index_bytes",
    "extra_bytes", "extra_body_bytes", "extra_index_bytes", "choice_bytes", "page_bytes",
    "choices", "pages", "resident_first", "initial_confirmed", "initial_missing",
    "read_confirmed", "read_missing", "budget_skips", "fail_open", "event_missing", "read_errors",
)
QUOTAS = dict(regression=75, blind=90, acceptance=75)


def public_batch():
    """No sealed or user-provided suites. Exclude questions requiring per-test policy overlays."""
    selected, seen = [], set()
    for suite, limit in QUOTAS.items():
        ranked = sorted(quality_eval.cases(suite), key=lambda r: sha256((suite + r["id"]).encode()).digest())
        n = 0
        for row in ranked:
            key = row["query"].casefold().strip()
            if key in seen or row["expect"] == "blocked" or row.get("stale") or row.get("disabled"):
                continue
            selected.append(dict(suite=suite, id=row["id"], query=row["query"]))
            seen.add(key)
            n += 1
            if n == limit:
                break
        if n != limit:
            raise ValueError("insufficient distinct public examples")
    return sorted(selected, key=quality_eval.fingerprint)


def warmup(batch):
    held = {r["query"] for r in batch}
    pool = [r for r in quality_eval.cases("blind") if r["query"] not in held]
    # A direct, unambiguous match can legitimately skip vector initialization.
    # Start with a generic public request and verify the in-memory index is populated.
    return ([r["query"] for r in pool if r["group"] == "none"][:1]
            + [r["query"] for r in pool if r["group"] == "task"][:3])


def order(i):
    return ARMS[::-1] if i % 2 else ARMS


def p95(ordered):
    return ordered[ceil(.95 * len(ordered)) - 1]


def distribution(values):
    times = sorted(values)
    return dict(n=len(times), median=round(median(times), 3), p95=round(p95(times), 3)) if times else dict(n=0)


def comparison(before, after):
    delta = after - before
    return dict(delta_ms=round(delta, 3), delta_pct=round(100 * delta / before, 2),
                investigate=delta > 20 and delta > .20 * before)


def summary(rows):
    totals = {k: sum(r.get(k, 0) for r in rows) for k in COUNTERS}
    return dict(
        requests=len(rows), **totals,
        first_ms=distribution(r["first_ms"] for r in rows),
        round_ms=distribution(r["round_ms"] for r in rows),
        round_with_choice_ms=distribution(r["round_ms"] for r in rows if r.get("choices")),
        round_with_page_ms=distribution(r["round_ms"] for r in rows if r.get("pages")),
        round_with_both_ms=distribution(r["round_ms"] for r in rows if r.get("choices") and r.get("pages")),
    )


def snapshot(source, target):
    from skill_engine.workspace import Workspace, WorkspaceView

    state = WorkspaceView(source).snapshot("codex")
    if not state["enabled"]:
        raise ValueError("paused Codex test policy")
    work = Workspace(target)
    work.register("codex")
    if state["rules"]:
        work.change("codex", 0, changes=state["rules"])
    shutil.copyfile(source / "sources.toml", target / "sources.toml")
    shutil.copytree(source / "versions", target / "versions")
    return quality_eval.fingerprint([state, sha256((target / "sources.toml").read_bytes()).hexdigest()])


def first_missing(total, included):
    return next((str(i) for i in range(1, total + 1) if i not in included), None)


def receipt(row, prefix, success):
    row[prefix + ("_confirmed" if success else "_missing")] += 1


def charge(row, body, key, parts):
    size = len(body.encode())
    row["extra_bytes"] += size
    row["extra_body_bytes" if parts else "extra_index_bytes"] += size
    row[key + "_bytes"] += size
    row["choices" if key == "choice" else "pages"] += 1
    return size


def legacy_round(service, context, event, row):
    from skill_engine import sections, usage

    meta = event["usage"]
    total, parts = meta["part_count"], meta["initial_parts"]
    row["initial_body_bytes" if parts or not total else "initial_index_bytes"] = len(context.encode())
    part = first_missing(total, parts)
    if part:
        ref = re.search(r" section ([a-f0-9]{64}) N", context)[1]
        body = sections.read_section(ref, part, home=service.home, workspace=service.workspace.root,
                                     project=service.project)
        size = charge(row, body, "page", True)
        receipt(row, "read", usage.write_receipt(service.workspace.events.path, ref, part, size,
                                                 secrets.token_hex(16)))


def cooperative_round(service, context, event, row):
    from skill_engine import choice_usage, desktop_session

    def choose(ref, part):
        ans = desktop_session.select(service, "skill_choose", dict(reference=ref, part=part))
        if ans["status"] == "budget":
            row["budget_skips"] += 1
        elif ans["context"]:
            charge(row, ans["context"], "choice" if part == "start" else "page", ans["parts"])
            receipt(row, "read", choice_usage.confirm_read(
                service.workspace.events.path, ans.get("receipt"), ans["context"]))
        else:
            row["read_errors"] += 1
        return ans

    data = event["cooperation"]
    wire = context.encode()
    if data["initial_bytes"] != len(wire):
        raise ValueError("initial byte mismatch")
    row.update({k: data[k] for k in ("summary_bytes", "initial_body_bytes")})
    row["initial_index_bytes"] = data["index_bytes"]
    next_read = None
    # Use only references in the returned desktop context. The event provides
    # the on-wire boundaries and part numbers; no expected skill is consulted.
    for group in data["groups"]:
        n = group["initial_bytes"]
        block, wire = wire[:n].decode(), wire[n:]
        if not n or not group["candidates"]:
            continue
        first = group["candidates"][0]
        if first["mode"] == "resident":
            row["resident_first"] += 1
            continue
        total, parts = first["part_count"], group["parts"]
        if group["decision"] == "ambiguous" or not parts:
            suffix = "start" if group["decision"] == "ambiguous" else "N"
            ref = re.search(r"skill_choose (c2-[a-f0-9]{48}) " + suffix + r"\b", block)[1]
            read = choose(ref, "start")
            total, parts = read.get("part_count", 0), read["parts"]
        elif total > len(parts):
            ref = re.search(r"skill_choose (c2-[a-f0-9]{48}) N\b", block)[1]
        else:
            continue
        part = first_missing(total, parts)
        if part and next_read is None:
            next_read = ref, part
    if wire:
        raise ValueError("unmatched bytes")
    if next_read:
        choose(*next_read)


def timed(service, cooperative, prompt, previous_id):
    from skill_engine import desktop, usage

    event_log = service.workspace.events
    delivery = secrets.token_hex(16)
    row = Counter()
    started = perf_counter()
    try:
        answer = desktop.route_text(service, prompt, str(service.project), delivery=delivery)
    except Exception:
        answer = None
        row["fail_open"] += 1
    row["first_ms"] = (perf_counter() - started) * 1000
    context = answer["hookSpecificOutput"]["additionalContext"] if answer else ""
    size = row["initial_bytes"] = len(context.encode())
    if size:
        try:
            ack = usage.confirm(event_log.path, delivery, size)
        except Exception:
            ack = False
        receipt(row, "initial", ack)
    tail = event_log.page(limit=1)["items"]
    if not tail or tail[0]["id"] <= previous_id:
        row["event_missing"] += 1
    else:
        previous_id = tail[0]["id"]
        if size and ack:
            try:
                (cooperative_round if cooperative else legacy_round)(service, context, tail[0], row)
            except Exception:
                row["read_errors"] += 1
    row["round_ms"] = (perf_counter() - started) * 1000
    row["metadata_encoded"] = getattr(service.index, "encoded", 0)
    return dict(row), previous_id


def worker(arm, checkout, home, model, work):
    # A fresh interpreter, engine and empty vector cache for each cold sample.
    sys.path.insert(0, checkout)
    batch = public_batch()
    prompts = warmup(batch) + [r["query"] for r in batch]
    started = perf_counter()
    from skill_engine import desktop
    from skill_engine.service import Service
    from skill_engine.workspace import Workspace

    if Path(desktop.__file__).resolve().parents[1] != Path(checkout).resolve():
        raise RuntimeError("unexpected desktop module checkout")
    service = Service(Path(home), "codex", model=Path(model), cache=Path(work) / "vectors",
                      workspace=Workspace(work), source="desktop")
    service.project = ROOT
    cooperative = arm == "cooperative"
    if cooperative:
        from skill_engine import desktop_session
        service = desktop_session.connect(service, secrets.token_hex(16))
    startup_ms = (perf_counter() - started) * 1000
    print(json.dumps(dict(startup_ms=startup_ms, corpus=quality_eval.fingerprint(batch))), flush=True)
    previous = 0
    for line in sys.stdin:
        row, previous = timed(service, cooperative, prompts[int(line)], previous)
        print(json.dumps(row), flush=True)


@contextmanager
def engine(arm, checkout, args, workspace):
    env = os.environ.copy()
    env.pop("SKILL_ENGINE_PROFILE", None)
    command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "_worker", arm,
               str(checkout), str(args.home), str(args.model), str(workspace)]
    with subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True) as child:
        def read():
            line = child.stdout.readline()
            if not line:
                raise RuntimeError("worker failed")
            return json.loads(line)

        def run(index):
            print(index, file=child.stdin, flush=True)
            return read()

        try:
            yield read(), run
        finally:
            child.stdin.close()


def benchmark(args):
    sys.path.insert(0, str(ROOT))
    all_rows = public_batch()
    batch = all_rows[:args.smoke] if args.smoke else all_rows
    warmups = warmup(all_rows)
    checkouts = dict(baseline=args.baseline, cooperative=ROOT)
    cold_count = 1 if args.smoke else args.cold_runs
    cold, hot = ({a: [] for a in ARMS} for _ in range(2))
    with TemporaryDirectory(prefix="skill-engine-paired-") as tmp:
        template = Path(tmp) / "input"
        snapshot_digest = snapshot(args.workspace, template)
        for repeat in range(cold_count):
            with ExitStack() as stack:
                services = {}
                for arm in order(repeat):
                    workspace = Path(tmp) / (arm + str(repeat))
                    shutil.copytree(template, workspace, ignore=shutil.ignore_patterns("events.sqlite*"))
                    ready, run = stack.enter_context(engine(arm, checkouts[arm], args, workspace))
                    if ready["corpus"] != quality_eval.fingerprint(all_rows):
                        raise ValueError("corpus changed during measurement")
                    setup = ready["startup_ms"]
                    first = run(0)
                    first["startup_ms"] = setup
                    first["cold_first_ms"] = setup + first["first_ms"]
                    cold[arm].append(first)
                    services[arm] = run
                if repeat + 1 == cold_count:
                    # Reuse the last pair without process restarts. Exclude all
                    # warmups and alternate AB / BA within every measured pair.
                    for i in range(1, len(warmups)):
                        for arm in order(i):
                            warm = services[arm](i)
                            if i == len(warmups) - 1 and not warm["metadata_encoded"]:
                                raise RuntimeError("metadata index was not warmed")
                    for i in range(len(batch)):
                        for arm in order(i):
                            hot[arm].append(services[arm](len(warmups) + i))

    arms = {}
    for arm in ARMS:
        start = cold[arm]
        arms[arm] = dict(
            code_sha256=quality_eval.fingerprint({
                p.relative_to(checkouts[arm]).as_posix(): sha256(p.read_bytes()).hexdigest()
                for p in (checkouts[arm] / "skill_engine").rglob("*")
                if p.is_file() and p.suffix in (".py", ".json", ".toml")
            }),
            cold=dict(**summary(start), metadata_encoded=[r["metadata_encoded"] for r in start],
                      startup_ms=distribution(r["startup_ms"] for r in start),
                      cold_first_ms=distribution(r["cold_first_ms"] for r in start)),
            warm=summary(hot[arm]),
        )
    tails = [p95(sorted(r["first_ms"] for r in hot[arm])) for arm in ARMS]
    return dict(
        schema=1, mode="smoke" if args.smoke else "paired", python=platform.python_version(),
        machine=platform.machine(), retrieval="MiniLM CPU", selector="first_per_group_then_one_missing_page",
        evidence="scripted_desktop_receipts_no_llm", latency="route_text_including_record",
        cold="engine_import_model_fresh_cache_connection_and_first_route_excluding_interpreter",
        round="route_text_plus_receipt_event_lookup_choices_and_one_page_if_available",
        baseline="same_checkout_stable" if args.baseline == ROOT else "external_checkout_stable",
        sample_sha256=quality_eval.fingerprint(batch), source_policy_sha256=snapshot_digest,
        suites=dict(Counter(row["suite"] for row in batch)), warmups=len(warmups),
        profiles=arms, warm_p95=comparison(*tails),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=ROOT)
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--smoke", type=int, choices=range(1, 25), help="short diagnostic, not a release run")
    parser.add_argument("--cold-runs", type=int, choices=(3, 4, 5), default=3)
    parser.add_argument("--out", type=Path, help="create a new metadata-only JSON report")
    args = parser.parse_args()
    for attr in ("baseline", "workspace", "home", "model"):
        setattr(args, attr, getattr(args, attr).expanduser().resolve())
    if args.out and args.out.exists():
        parser.error("--out requires a new path")
    result = benchmark(args)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with args.out.open("x", encoding="utf-8") as out:
            print(text, file=out)
    else:
        print(text)
    return int(any(
        arm[phase][metric] for arm in result["profiles"].values() for phase in ("cold", "warm")
        for metric in ("fail_open", "event_missing", "read_errors", "initial_missing", "read_missing")
    ))


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["_worker"]:
            worker(*sys.argv[2:])
        else:
            raise SystemExit(main())
    except Exception as exc:
        print(f"Benchmark aborted ({type(exc).__name__}).", file=sys.stderr)
        raise SystemExit(2)
