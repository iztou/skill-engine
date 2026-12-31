"""Upgrade a disposable v1 backup and rehearse rollback without opening host skills or sessions."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
NEW = ROOT / "skill-engine.py"
OLD_VERSION, NEW_VERSION = "1.0.0", "1.1.0rc1"
APP = "skill-engine.pyz"
DATABASES = ("console.sqlite", "events.sqlite")
QUESTION = "Should I use rivet-check or gauge-check for these samples?"


def digest(value):
    return sha256(value).hexdigest()


def cli(tmp, executable, *args, denied=False, profile=None):
    # The old checkout intentionally has no venv. Use the same interpreter for both real CLIs.
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), TMPDIR=str(tmp), CODEX_HOME=str(tmp / ".codex"),
               XDG_CONFIG_HOME=str(tmp / "config"), XDG_CACHE_HOME=str(tmp / "cache"),
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    if profile:
        env["SKILL_ENGINE_PROFILE"] = profile
    options = ["-I"] if executable.suffix == ".pyz" else ["-s"]
    result = subprocess.run([sys.executable, "-B", *options, executable, *args], env=env, cwd=tmp,
                            stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=45)
    if denied:
        assert result.returncode == 1 and not result.stdout, f"expected denial for {args[0]}"
        assert "selection unavailable" in json.loads(result.stderr)["error"]
        return
    if result.returncode:
        # Never echo a command that may carry a transient grant or a private path.
        raise RuntimeError(f"{executable.name}: {args[0]} failed ({result.returncode})")
    if args[0] == "--version":
        return result.stdout.strip().removeprefix("skill-engine ")
    return json.loads(result.stdout)


def restore(tmp, version, archive, target):
    info = cli(tmp, version, "restore", "--archive", archive, "--workspace", target)
    assert not (target / "choices.sqlite").exists()
    return info["adapters_to_restage"]


def paused(tmp, host, work):
    value = cli(tmp, host / APP, "offer", QUESTION, "--workspace", work)
    return value["decision"] == "blocked" and value["reason"] == "protocol_disabled"


def table_state(db, clear_bundles=False, event_limit=None):
    db.execute("PRAGMA trusted_schema=OFF")
    assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
    assert not db.execute("PRAGMA foreign_key_check").fetchone()
    result = {}
    for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'"):
        assert name.replace("_", "").isalnum()
        sql = f'SELECT * FROM "{name}"'
        columns = [c[0] for c in db.execute(sql + " LIMIT 0").description]
        # A stable route can append events *and* context_returns. Scope all original
        # evidence to those event IDs, including histories with gaps in the sequence.
        key = "id" if name == "events" else "turn_event" if name == "context_links" else "event_id"
        if event_limit is not None and key in columns:
            rows = db.execute(sql + f' WHERE "{key}" IN (SELECT id FROM events ORDER BY id LIMIT ?)',
                              (event_limit,))
        else:
            rows = db.execute(sql)
        signatures = []
        for row in rows:
            record = dict(zip(columns, row))
            if name == "agents" and clear_bundles:
                record["bundle"] = ""
            # Hash typed values, including BLOBs, never output a row or a workspace path.
            raw = json.dumps(record, default=lambda b: {"blob": b.hex()}, sort_keys=True)
            signatures.append(digest(raw.encode()))
        result[name] = dict(rows=len(signatures), sha256=digest("".join(sorted(signatures)).encode()))
    return result


def snapshot(source, clear_bundles=False):
    """Compare table data, not SQLite page layouts, and all version and registry files."""
    def inspect(keys, read):
        assert "choices.sqlite" not in keys
        metadata = {k: digest(read(k)) for k in keys if k not in (*DATABASES, "manifest.json")}
        assert all(k in ("sources.toml", "sources.toml.bak") or k.startswith(
            ("versions/objects/", "versions/history/")) for k in metadata)
        tables = {}
        for name in DATABASES:
            with closing(sqlite3.connect(":memory:")) as db:
                db.deserialize(read(name))
                tables[name] = table_state(db, clear_bundles)
        return dict(tables=tables, sources_sha256=metadata["sources.toml"],
                    previous_sources_sha256=metadata["sources.toml.bak"],
                    objects=sum(n.startswith("versions/objects/") for n in metadata),
                    histories=sum(n.startswith("versions/history/") for n in metadata),
                    files_sha256=digest(json.dumps(metadata, sort_keys=True).encode()))

    if source.is_file():
        with ZipFile(source) as archive:
            return inspect(archive.namelist(), archive.read)
    members = ["sources.toml", "sources.toml.bak", *(p.relative_to(source).as_posix()
               for p in (source / "versions").rglob("*") if p.is_file())]
    return inspect(members, lambda name: (source / name).read_bytes())


def previous_rows(work, before):
    """Compare the original event prefix and every other pre-existing table after pilot writes."""
    for name, expected in before["tables"].items():
        count = expected.get("events", {}).get("rows")
        with closing(sqlite3.connect((work / name).as_uri()+"?mode=ro", uri=True)) as db:
            current = table_state(db, event_limit=count)
        for table, value in expected.items():
            if table != "sqlite_sequence":  # auto-increment advances as new events arrive
                assert value == current[table], f"original rows changed: {table}"


def unchanged(before, after):
    for key in before.keys() - {"tables"}:
        assert before[key] == after[key], key
    for db, tables in before["tables"].items():
        for name, state in tables.items():
            assert state == after["tables"][db][name], f"old table changed: {name}"


def stage(tmp, old_cli, archive):
    assert not archive.is_symlink() and not old_cli.is_symlink()
    source = tmp / "pre.zip"
    shutil.copyfile(archive, source)
    work, old = tmp / "workspace", tmp / "v1 restored"
    # Validate using the previous release before doing anything with archived data.
    reset_count = restore(tmp, old_cli, source, old)
    original = snapshot(source)
    cleared = snapshot(source, True)
    assert snapshot(old) == cleared
    # Recreate the pre-upgrade state including its inert launch *references*. No bundles are run.
    shutil.copytree(old, work)
    with ZipFile(source) as files:
        for name in DATABASES:
            (work / name).write_bytes(files.read(name))
    assert snapshot(work) == original
    # Use a standalone, synthetic library and a non-targeted identity. External paths must stay inert.
    entries = tomllib.loads((work / "sources.toml").read_text())["sources"]
    assert all(row.get("agents") and "generic" not in row["agents"] for row in entries)
    implementations = [r for r in entries if r.get("dynamic")]
    assert len(implementations) == original["objects"] == original["histories"] == 25
    for entry in implementations:
        sha = entry["guide_sha256"]
        assert digest((work / "versions" / "objects" / sha / "SKILL.md").read_bytes()) == sha
    with closing(sqlite3.connect((work/"console.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
        assert db.execute("SELECT enabled FROM agents WHERE agent='generic'").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM agents WHERE bundle!=''").fetchone() == (reset_count,)
    library = tmp / "synthetic"
    for name in ("rivet-check", "gauge-check"):
        folder = library / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: sample inspection procedure\n---\n# {name}\n"
            + "Inspect the synthetic sample.\n" * 260 + "\n## End\nREHEARSAL_END\n")
    return work, old, library, original, cleared, reset_count


def stable(tmp, app, work, *, profile=None):
    result = cli(tmp, app, "route", "rivet-check", "--read", "--workspace", work, profile=profile)
    assert result["decision"] == "select" and result["selected"] == "rivet-check"
    assert "REHEARSAL_END" in result["document"]["content"]
    assert not ({"groups", "reference", "receipt"} & result.keys())
    return digest(json.dumps(result, sort_keys=True).encode())


def prove(tmp, app, work):
    challenge = cli(tmp, app, "probe", "--workspace", work)
    reply = cli(tmp, app, "choose", challenge["reference"], "start", "--workspace", work)
    assert reply["status"] == "ready"
    return reply["proof"]


def pending(tmp, app, work, proof):
    response = cli(tmp, app, "offer", QUESTION, "--workspace", work, "--proof", proof)
    assert response["decision"] == "ambiguous"
    group, = response["groups"]
    options = {item["skill"]:item["reference"] for item in group["candidates"]}
    assert set(options) == {"rivet-check", "gauge-check"}
    return options["rivet-check"]


def revoke_trial(tmp, host, work, baseline):
    app = host / APP
    proof = prove(tmp, app, work)
    first = pending(tmp, app, work, proof)
    read = cli(tmp, app, "choose", first, "start", "--workspace", work)
    assert read["status"] == "returned" and read["parts"]
    last = read["part_count"]
    assert last not in read["parts"]
    extra = cli(tmp, app, "choose", first, str(last), "--workspace", work)
    assert extra["parts"] == [last] and "REHEARSAL_END" in extra["context"]
    spare = pending(tmp, app, work, proof)
    challenge = cli(tmp, app, "probe", "--workspace", work)["reference"]
    attempts = [("choose", first, "index"), ("choose", spare, "start"), ("choose", challenge, "start"),
                ("offer", QUESTION, "--proof", proof)]
    for state in ("disable", "enable"):
        result = cli(tmp, app, "choices", state, "--workspace", work)
        assert result["enabled"] == (state == "enable")
        if state == "disable":
            assert paused(tmp, host, work)
            cli(tmp, app, "probe", "--workspace", work, denied=True)
        for args in attempts:
            cli(tmp, app, *args, "--workspace", work, denied=True)
        assert stable(tmp, app, work, profile="stable") == baseline
    # Re-enabling must work for fresh capabilities, not just reject the old ones.
    fresh = pending(tmp, app, work, prove(tmp, app, work))
    assert cli(tmp, app, "choose", fresh, "start", "--workspace", work)["status"] == "returned"
    return len(attempts)


def exercise(tmp, old_cli, archive):
    assert cli(tmp, old_cli, "--version") == OLD_VERSION and cli(tmp, NEW, "--version") == NEW_VERSION
    work, old, library, before, cleared, resets = stage(tmp, old_cli, archive)
    host = tmp / "standalone"
    app = host / APP
    cli(tmp, old_cli, "install", "--workspace", work, "--home", host, "--library", library)
    assert cli(tmp, app, "--version") == OLD_VERSION
    old_app = digest(app.read_bytes())
    baseline = stable(tmp, app, old)
    backup = tmp / "manual.zip"
    cli(tmp, app, "backup", "--workspace", work, "--out", backup)
    assert snapshot(backup) == before
    automatic = tmp / "upgrade.zip"
    assert cli(tmp, NEW, "upgrade", "--workspace", work, "--home", host, "--backup", automatic)["refreshed"]
    assert cli(tmp, app, "--version") == NEW_VERSION
    assert snapshot(automatic) == before
    upgraded = snapshot(work)
    unchanged(before, upgraded)
    assert stable(tmp, app, work) == baseline
    attempts = revoke_trial(tmp, host, work, baseline)

    # Capture a paused, post-pilot state with real v2 history and restore it in a fresh directory.
    cli(tmp, app, "choices", "disable", "--workspace", work)
    assert paused(tmp, host, work)
    previous_rows(work, before)
    after = snapshot(work)
    assert after["files_sha256"] == before["files_sha256"]
    assert after["tables"]["console.sqlite"]["choice_policy"]["rows"] == 1
    history = after["tables"]["events.sqlite"]
    assert history["choice_requests"]["rows"] == 3 and history["choice_reads"]["rows"] == 3
    backup = tmp / "post-pilot.zip"
    cli(tmp, app, "backup", "--workspace", work, "--out", backup)
    assert snapshot(backup) == after
    portable = snapshot(backup, True)
    restored = tmp / "recovered"
    assert restore(tmp, NEW, backup, restored) == resets
    assert snapshot(restored) == portable
    assert paused(tmp, host, restored), "restoring a paused workspace re-enabled choices"
    cli(tmp, app, "probe", "--workspace", restored, denied=True)
    cli(tmp, app, "choices", "enable", "--workspace", restored)
    pending(tmp, app, restored, prove(tmp, app, restored))
    assert paused(tmp, host, work), "a recovery changed the source workspace"

    # A rollback may use either the exact pre-upgrade state or the retained post-pilot history.
    rollback = tmp / "rollback"
    assert restore(tmp, old_cli, automatic, rollback) == resets
    assert snapshot(rollback) == cleared
    previous = tmp / "v1 standalone"
    cli(tmp, old_cli, "install", "--library", library, "--workspace", rollback, "--home", previous)
    assert digest((previous / APP).read_bytes()) == old_app
    assert cli(tmp, previous / APP, "--version") == OLD_VERSION
    assert stable(tmp, previous / APP, rollback) == baseline
    carry = tmp / "v1 with pilot"
    assert restore(tmp, old_cli, backup, carry) == resets
    assert snapshot(carry) == portable
    previous_rows(carry, cleared)
    assert stable(tmp, previous / APP, carry) == baseline
    # Re-entering v2 after v1 activity also must preserve earlier v2 request/read records.
    cli(tmp, NEW, "upgrade", "--workspace", carry, "--backup", tmp / "second.zip")
    carried = snapshot(carry)
    for name in ("choice_requests","choice_reads"):
        assert carried["tables"]["events.sqlite"][name] == history[name]
    assert paused(tmp, host, carry)
    return dict(from_version=OLD_VERSION, to_version=NEW_VERSION, pre=before,
                post=after, restored_bundle_references_cleared=resets,
                revoked_attempts_per_state=attempts, paused_restores_checked=2, stable_route_sha256=baseline,
                old_launcher_sha256=old_app, restored_history_tables=2, ephemeral_databases_restored=0,
                original_event_rows_verified=before["tables"]["events.sqlite"]["events"]["rows"],
                history_rows_added=history["events"]["rows"]-before["tables"]["events.sqlite"]["events"]["rows"])


def main():
    if not __debug__:
        raise RuntimeError("run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="v1.0.0 source checkout")
    parser.add_argument("--archive", type=Path, required=True, help="v1 pilot workspace backup")
    parser.add_argument("--out", type=Path, help="new metadata-only report")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        result = exercise(Path(folder).resolve(), args.baseline.absolute() / "skill-engine.py", args.archive)
    if args.out:
        with args.out.open("x") as out:
            json.dump(result,out,indent=2,sort_keys=True)
            out.write("\n")
    print("Rollback rehearsal passed: v1 → v2 pilot → v1 → v2, snapshots, history and revocation verified.")


if __name__ == "__main__":
    main()
