"""The shared payload for standalone launches and source releases."""

from importlib.resources import files
import io
from pathlib import Path
import zipfile

NOTICES = ("LICENSE", "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.zh-CN.md")


def _notices(package):
    # In a checkout or pyz these live at the root. An installed wheel puts
    # them in its adjacent PEP 639 directory, outside the import package.
    root = package.parent
    if isinstance(root, Path):
        matches = list(root.glob("skill_engine_local-*.dist-info"))
        if matches:
            if len(matches) != 1 or matches[0].is_symlink():
                raise ValueError("ambiguous or linked Skill Engine wheel metadata")
            root = matches[0] / "licenses"
            if root.is_symlink():
                raise ValueError("linked license directory")
        elif not (root / "pyproject.toml").is_file():
            raise ValueError("missing Skill Engine release metadata")
    for name in NOTICES:
        item = root.joinpath(name)
        if getattr(item, "is_symlink", lambda: False)() or not item.is_file():
            raise ValueError(f"missing or linked {name}")
        body = item.read_bytes()
        if not body.strip():
            raise ValueError(f"empty {name}")
        yield name, body


def package_data():
    """No directory recursion, generated state, caches, private files or links."""
    package = files("skill_engine")
    assets = {"": (".py",), "governance": (".py",),
              "web": (".html", ".css", ".js", ".mjs", ".svg"), "rules": (".json",)}
    data = dict(_notices(package))
    for folder, suffixes in assets.items():
        directory = package.joinpath(folder) if folder else package
        if getattr(directory, "is_symlink", lambda: False)():
            raise ValueError("linked package folder")
        if not directory.is_dir():
            continue
        for item in directory.iterdir():
            if item.name.startswith(".") or not item.name.endswith(suffixes):
                continue
            if getattr(item, "is_symlink", lambda: False)() or not item.is_file():
                raise ValueError("unexpected package member")
            name = "/".join(part for part in ("skill_engine", folder, item.name) if part)
            data[name] = item.read_bytes()
    if not {"skill_engine/cli.py", "skill_engine/web/index.html"}.issubset(data):
        raise ValueError("incomplete Skill Engine package")
    return data


def application(data, *, installed):
    main = (
        "from skill_engine.lifecycle import installed_main as main"
        if installed
        else "from skill_engine.cli import main"
    )
    entry = (main + "\nraise SystemExit(main())\n").encode()
    result = io.BytesIO()
    result.write(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(result, "w") as app:
        # A fresh ZipInfo uses a fixed 1980 epoch. Ignore source file mtimes
        # and umask so two builds of the same source have the same digest.
        for path, body in sorted({"__main__.py": entry, **data}.items()):
            info = zipfile.ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            app.writestr(info, body, compress_type=zipfile.ZIP_DEFLATED)
    return result.getvalue()
