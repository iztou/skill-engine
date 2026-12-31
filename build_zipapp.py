"""Build a deterministic zipapp and, on request, an offline wheel and checksums."""
import argparse
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from skill_engine.distribution import NOTICES, application, package_data

ROOT = Path(__file__).resolve().parent


def wheel(staging, data):
    # Build from the exact same payload. A stale build/, local configuration or
    # generated egg-info in the checkout must not change the resulting wheel.
    source = staging / "source"
    for name, body in data.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        path.chmod(0o644)
    for name in ("pyproject.toml", "README.md"):
        file = ROOT / name
        if file.is_symlink() or not file.is_file():
            raise ValueError("invalid release metadata")
        shutil.copyfile(file, source / name)
    env = dict(os.environ, SOURCE_DATE_EPOCH="315532800", UV_OFFLINE="1",
               PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    try:
        available = int(version("setuptools").split(".", 1)[0]) >= 77
    except (PackageNotFoundError, ValueError):
        available = False
    if available:
        cmd = [sys.executable, "-B", "-c", "from setuptools.build_meta import build_wheel; "
               "import sys; build_wheel(sys.argv[1])", str(staging)]
    elif shutil.which("uv"):
        cmd = ["uv", "build", "--offline", "--no-config", "--wheel", "--out-dir", str(staging)]
    else:
        raise RuntimeError("wheel requires setuptools>=77 or an offline uv build cache")
    # Wheel ZIP entries retain the build backend's file modes. Set a child-only
    # mask so a private parent shell still creates byte-identical packages.
    result = subprocess.run(
        cmd, env=env, cwd=source, capture_output=True, text=True, timeout=120,
        umask=0o022 if os.name == "posix" else -1,
    )
    if result.returncode:
        raise RuntimeError(result.stderr or "offline wheel build failed")
    path, = staging.glob("*.whl")
    with zipfile.ZipFile(path) as archive:
        payload = {name: archive.read(name) for name in archive.namelist() if name.startswith("skill_engine/")}
        for name in NOTICES:
            entry, = (p for p in archive.namelist() if p.endswith(f".dist-info/licenses/{name}"))
            payload[name] = archive.read(entry)
        if payload != data or any(not name.startswith("skill_engine/") and ".dist-info/" not in name
                                  for name in archive.namelist()):
            raise ValueError("wheel does not match release payload")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--wheel", action="store_true", help="also build the wheel and SHA256SUMS")
    args = parser.parse_args()
    target = args.out_dir.expanduser().absolute()
    if target.is_symlink() or target == target.parent:
        raise ValueError("invalid output folder")
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        staging = Path(tmp).resolve()
        data = package_data()
        pyz = staging / "skill-engine.pyz"
        pyz.write_bytes(application(data, installed=False))
        pyz.chmod(0o755)
        artifacts = [pyz]
        if args.wheel:
            artifacts.append(wheel(staging, data))
            sums = staging / "SHA256SUMS"
            sums.write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                                    for p in artifacts), encoding="ascii")
            artifacts.append(sums)
        for path in artifacts:
            dest = target / path.name
            path.replace(dest)
            print(dest)


if __name__ == "__main__":
    main()
