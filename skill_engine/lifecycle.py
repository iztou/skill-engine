"""Standalone CLI defaults, installation and workspace maintenance."""

from pathlib import Path


def register(commands):
    """Keep the normal routing parser and dependencies unchanged."""

    def sub(name, help_text, *required):
        p = commands.add_parser(name, help=help_text)
        p.set_defaults(lifecycle=True)
        for key in required:
            p.add_argument("--" + key, type=Path, required=True)
        return p

    install = sub("install", "create an offline, standalone directory-backed installation", "home")
    install.add_argument("--library", type=Path, help="explicit directory of local skill folders")
    install.add_argument("--workspace", type=Path, help="default: HOME/workspace")
    sub(
        "backup",
        "save a private workspace archive, excluding launchers and external skills",
        "workspace",
        "out",
    )
    sub("restore", "validate an archive and restore it to a new workspace", "archive", "workspace")
    sub("migrate", "copy an existing workspace into a new upgraded workspace", "workspace", "out")
    upgrade = sub("upgrade", "back up a workspace and upgrade its schema", "workspace", "backup")
    upgrade.add_argument("--home", type=Path, help="also update a standalone application from this build")
    uninstall = sub("uninstall", "preview removal of the standalone app, keeping local data", "home")
    uninstall.add_argument("--apply", action="store_true", help="remove just the launcher and marker")


def run(args):
    if args.command in {"install", "uninstall"}:
        return install(args) if args.command == "install" else uninstall(args)
    if args.command == "upgrade":
        return upgrade(args)
    from .portable_archive import backup, restore, migrate

    if args.command == "backup":
        return backup(args.workspace, args.out)
    if args.command == "restore":
        return restore(args.archive, args.workspace)
    if args.command == "migrate":
        return migrate(args.workspace, args.out)
    raise ValueError("unexpected maintenance operation")


def installed_main():
    """Run the installed launcher with defaults scoped to its own installation."""
    import sys
    from .cli import main

    return main(installed_home=Path(sys.argv[0]).resolve().parent)


def installed_scope(args, home):
    """Resolve the effective home after argparse handles --, repeated flags and positional text."""
    from .portable_home import MARKER, settings

    if getattr(args, "lifecycle", False) or not hasattr(args, "home") or not hasattr(args, "workspace"):
        return
    if getattr(args, "snapshot", None) or getattr(args, "governance_snapshot", None):
        return

    # Section and governance have an optional home outside the common parser.
    args.home = args.home or home
    if args.home is None or args.workspace is not None:
        return
    target = args.home.expanduser().resolve()
    if target != home and not (target / MARKER).is_file():
        return
    config = settings(target)
    # Hand-written directory catalogs have no installation receipt. They keep
    # the same explicit workspace opt-in as a Skills Manager catalog.
    if target == home or config.get("launcher"):
        args.home = target
        args.workspace = target / config["workspace"]


def _path(path):
    path = path.expanduser().absolute()
    if path == path.parent or path.is_symlink() or ".." in path.parts:
        raise ValueError("use a non-root path without symbolic links or parent references")
    return path.parent.resolve() / path.name


def _write(path, content, mode, replace=False):
    """Publish only a completed file. New installs never overwrite other files."""
    import os
    import tempfile

    fd, tmp = tempfile.mkstemp(prefix=".install-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
            fh.flush()
            os.fchmod(fh.fileno(), mode)
            os.fsync(fh.fileno())
        if replace:
            os.replace(tmp, path)
        else:
            os.link(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _publish(home, marker, *, previous=None):
    from hashlib import sha256
    import json
    from .distribution import application, package_data
    from .portable_home import MARKER, APP

    body = application(package_data(), installed=True)
    marker["launcher"] = sha256(body).hexdigest()
    raw = (json.dumps(marker, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    _write(home / APP, body, 0o700, previous is not None)
    try:
        _write(home / MARKER, raw, 0o600, previous is not None)
    except Exception:
        if previous is None:
            (home / APP).unlink()
        else:
            _write(home / APP, previous, 0o700, True)
        raise


def install(args):
    from .portable_home import no_manager, MARKER, APP, check_library
    from .workspace import Workspace

    home = _path(args.home)
    no_manager(home)
    for f in (home / MARKER, home / APP):
        if f.exists() or f.is_symlink():
            raise FileExistsError("installation path already in use, use upgrade for a managed install")
    library = _path(args.library) if args.library else home / "skills"
    workspace = _path(args.workspace) if args.workspace else home / "workspace"
    no_manager(workspace)
    if (
        workspace.is_symlink()
        or library.is_symlink()
        or workspace.is_relative_to(library)
        or library.is_relative_to(workspace)
        or home.is_relative_to(workspace)
        or home.is_relative_to(library)
    ):
        raise ValueError("library, home and workspace must be distinct")
    if args.library:
        check_library(library)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not args.library:
        library.mkdir(mode=0o700, exist_ok=True)
    check_library(library)
    if workspace.exists() and any(workspace.iterdir()):
        from .portable_archive import validate_workspace

        validate_workspace(workspace)
    else:
        Workspace(workspace)
    marker = dict(
        schema=1,
        type="directory",
        library=str(library) if args.library else "skills",
        workspace=str(workspace) if args.workspace else "workspace",
    )
    _publish(home, marker)
    return dict(
        schema=1,
        launcher=str(home / APP),
        home=str(home),
        library=str(library),
        workspace=str(workspace),
        backend="directory",
    )


def _installation(home):
    from hashlib import sha256
    from .portable_home import settings, APP

    config = settings(home)
    app = home / APP
    if app.is_symlink() or not app.is_file() or app.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("missing or invalid application file")
    body = app.read_bytes()
    if config.get("launcher") != sha256(body).hexdigest():
        raise ValueError("standalone application changed, preserving files")
    return config, body


def uninstall(args):
    from .portable_home import APP, MARKER

    home = _path(args.home)
    marker, _ = _installation(home)
    files = [home / APP, home / MARKER]
    if args.apply:
        for path in files:
            path.unlink()
    return dict(
        schema=1,
        preview=not args.apply,
        files=[str(p) for p in files],
        preserved=[str(home / marker[k]) for k in ("library", "workspace")],
    )


def upgrade(args):
    from .portable_archive import backup
    from .workspace import Workspace

    work = _path(args.workspace)
    if args.home:
        home = _path(args.home)
        marker, old = _installation(home)
        if home / marker["workspace"] != work:
            raise ValueError("workspace is not part of this installation")
    result = backup(work, args.backup)
    Workspace(work)
    if args.home:
        _publish(home, marker, previous=old)
    return dict(schema=1, backup=result["archive"], workspace=str(work), refreshed=bool(args.home))
