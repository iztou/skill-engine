"""Exercise both release artifacts offline, with an empty home and a fresh interpreter."""

import argparse
from email.parser import BytesHeaderParser
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
VERSION = PROJECT["version"]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_licenses(path):
    with zipfile.ZipFile(path) as archive:
        prefix = ""
        if path.suffix == ".whl":
            info, = (n for n in archive.namelist() if n.endswith(".dist-info/METADATA"))
            metadata = BytesHeaderParser().parsebytes(archive.read(info))
            require(metadata["License-Expression"] == PROJECT["license"], "incorrect wheel license")
            prefix = info.removesuffix("METADATA") + "licenses/"
        for name in PROJECT["license-files"]:
            doc = (ROOT / name).read_bytes()
            require(doc.strip() and archive.read(prefix + name) == doc, f"incorrect {name} in {path.name}")


def console_check(launcher, run_options, workspace):
    """Use a real ephemeral loopback server. Never print or persist the launch URL."""
    with subprocess.Popen(
        [*launcher, "console"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, **run_options
    ) as process:
        try:
            ready = select.select([process.stderr], [], [], 15)[0]
            line = process.stderr.readline().strip() if ready else ""
            banner = re.fullmatch(r"Skill Engine console http://127[.]0[.]0[.]1:(\d+)/#([\w-]+)", line)
            require(banner, "installed console did not start")

            def get(path, api=False):
                conn = http.client.HTTPConnection("127.0.0.1", int(banner[1]), timeout=5)
                try:
                    if api:
                        conn.request(
                            "POST",
                            path,
                            b"{}",
                            {"Content-Type": "application/json", "Authorization": "Bearer " + banner[2]},
                        )
                    else:
                        conn.request("GET", path)
                    response = conn.getresponse()
                    require(response.status == 200, f"console {path} returned {response.status}")
                    return response.read()
                finally:
                    conn.close()

            assets = re.findall(r'(?:href|src)="(/[^"]+)"', get("/").decode())
            require({"/locale.js", "/app.js", "/style.css", "/governance.js", "/governance.css"}.issubset(assets),
                    "missing console assets")
            for asset in assets:
                require(get(asset), f"empty console asset {asset}")
            report = json.loads(get("/api/init", True))
            require(
                report["count"] == 1 and Path(report["workspace"]) == workspace,
                "console loaded a different library or workspace",
            )
            return len(assets)
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def verify(kind, package, python, options):
    def run(cmd, *args, raw=False):
        result = subprocess.run([*cmd, *args], capture_output=True, text=True, timeout=15, **options)
        require(result.returncode == 0, f"{kind} {args[0]} failed: {result.stderr[:512]}")
        return result.stdout if raw else json.loads(result.stdout)

    base = options["cwd"]
    home = base / (kind + " home")
    work = home / "workspace"
    require(
        run(package, "--version", raw=True).strip() == "skill-engine " + VERSION,
        "package version differs from pyproject.toml",
    )
    result = run(package, "install", "--home", home)
    app = Path(result["launcher"])
    check_licenses(app)
    installed = [*python, app]
    require(
        run(installed, "--version", raw=True).strip() == "skill-engine " + VERSION,
        "installed version differs from pyproject.toml",
    )
    # Exercise all packaged profiles under zipimport as well as normal CLI routing.
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from skill_engine import candidate, retrieval, variant_rules; "
        "print(int(bool(retrieval.RULES and variant_rules.TASKS and candidate.patterns())))"
    )
    require(run(python, "-c", probe, app) == 1, "packaged rules failed to load")
    require(run(installed, "doctor")["skills"] == 0, "clean install is not empty")
    path = home / "skills/portable-demo/SKILL.md"
    path.parent.mkdir()
    path.write_text(
        "---\nname: portable-demo\ndescription: Demo\n---\n## Steps\n" + "步骤说明\n" * 950, encoding="utf-8"
    )
    audit = run(installed, "governance")
    require(audit["mode"] == "directory" and audit["summary"]["total"] == 1 and
            audit["skills"][0]["name"] == "portable-demo" and not audit["inputs"]["online"],
            "read-only governance on installed standalone home failed")
    decision = audit["skills"][0]["advice"]["assessment"]
    require(decision["why"] and decision["successor"]["answer"] and decision["losses"]
            and audit["summary"]["simplification"]["total"] == 0, "missing decision evidence")
    sample = run(installed, "probe")["reference"]
    proof = run(installed, "choose", sample, "start")["proof"]
    offered = run(installed, "offer", "--proof", proof, "portable-demo")
    first = offered["groups"][0]
    require(first["decision"] == "select" and first["limited"], "no local choice in installed home")
    ref = first["candidates"][0]["reference"]
    part = next(i for i in range(1,first["part_count"] + 1) if i not in first["parts"])
    require(run(installed, "choose", ref, str(part))["parts"] == [part], "v2 follow-up failed")
    result = run(installed, "route", "--segmented", "portable-demo")
    require(result["decision"] == "select", "standalone route failed")
    section = result["section"]
    require(
        section["count"] > 1 and "[2/" in run(installed, "section", section["reference"], "2", raw=True),
        "continuation failed",
    )
    assets = console_check(installed, options, work)
    archive = base / (kind + " backup.zip")
    upgraded = run(package, "upgrade", "--workspace", work, "--backup", archive, "--home", home)
    require(upgraded["refreshed"], "installed launcher not updated")
    copy = base / (kind + " restored")
    run(installed, "restore", "--archive", archive, "--workspace", copy)
    report = run(installed, "doctor", "--workspace", copy)
    require(report["backend"] == "directory" and report["skills"] == 1, "restored catalog mismatch")
    migrated = base / (kind + " migrated")
    run(installed, "migrate", "--workspace", copy, "--out", migrated)
    require(
        run(installed, "route", "portable-demo", "--workspace", migrated, "--read")["document"]["content"]
        == path.read_text(encoding="utf-8"),
        "migrated guide mismatch",
    )
    # Check that both launchers honor disabled skills even with an explicit home.
    disable = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from pathlib import Path; from skill_engine.workspace import Workspace; "
        "Workspace(Path(sys.argv[2])).change('generic', 0, changes={'portable-demo':'disabled'})"
    )
    run(python, "-c", disable, app, work, raw=True)
    for launcher in (installed, package):
        blocked = run(launcher, "route", "portable-demo", "--read", "--home", home)
        require(blocked["decision"] == "blocked" and "document" not in blocked, "disabled skill returned")
        require(not run(launcher, "search", "portable-demo", "--home", home)["matches"], "disabled skill ranked")
    run(package, "uninstall", "--home", home, "--apply")
    require(
        not app.exists() and path.is_file() and (work / "events.sqlite").is_file(),
        "uninstall did not preserve data",
    )
    return {"artifact": kind, "sections": section["count"], "assets": assets, "lifecycle": "ok"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pyz", type=Path, required=True)
    p.add_argument("--wheel", type=Path, required=True)
    args = p.parse_args()
    pyz, wheel = (path.resolve(strict=True) for path in (args.pyz, args.wheel))
    expected = {path.relative_to(ROOT).as_posix() for path in (ROOT / "skill_engine/rules").glob("*.json")}
    sums = pyz.parent / "SHA256SUMS"
    if sums.is_file() and pyz.parent == wheel.parent:
        require(
            sums.read_text()
            == "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (pyz, wheel)),
            "release checksums differ",
        )
    for archive in (wheel, pyz):
        check_licenses(archive)
        with zipfile.ZipFile(archive) as z:
            require(expected.issubset(z.namelist()), "missing packaged rules")
            classifier = "skill_engine/rules/roles.v1.json"
            require(z.read(classifier) == (ROOT / classifier).read_bytes(), "packaged classifier changed")
            for member in z.namelist():
                require(
                    not any(
                        part in {".console", ".models", ".cache", "__pycache__"}
                        for part in Path(member).parts
                    ),
                    "unexpected local package state",
                )
                require(str(ROOT).encode() not in z.read(member), "release contains a build path")
    with TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        env = dict(
            HOME=str(home),
            PATH=os.environ["PATH"],
            CODEX_HOME=str(home / ".codex"),
            PYTHONDONTWRITEBYTECODE="1",
            PIP_CONFIG_FILE=os.devnull,
            PIP_NO_INDEX="1",
            PIP_DISABLE_PIP_VERSION_CHECK="1",
        )
        options = dict(cwd=home, env=env)
        subprocess.run([sys.executable, "-I", "-B", "-m", "venv", "clean"], timeout=90, check=True, **options)
        python = [home / "clean/bin/python", "-I", "-B"]
        reports = [verify("pyz", [*python, pyz], python, options)]
        subprocess.run(
            [*python, "-m", "pip", "install", "--no-index", "--no-deps", "--no-compile", "--quiet", wheel],
            timeout=60,
            check=True,
            **options,
        )
        # Site-packages is shared. Unrelated top-level files must not take the
        # place of this project's wheel metadata when creating a launcher.
        site = Path(subprocess.check_output(
            [*python, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
            text=True, timeout=15, **options,
        ).strip())
        require(site.is_relative_to(home / "clean"), "unexpected venv package directory")
        for name in ("pyproject.toml", *PROJECT["license-files"]):
            with (site / name).open("xb") as decoy:
                decoy.write(b"# Unrelated project\n")
        reports.append(verify("wheel", [home / "clean/bin/skill-engine"], python, options))
        require(not (home / ".skills-manager").exists(), "install accessed a default Skills Manager")
        print(json.dumps(reports))


if __name__ == "__main__":
    main()
