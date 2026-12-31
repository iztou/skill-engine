#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
case "${1:-}" in
  --standalone)
    shift
    exec python3 -B -s "$root/skill-engine.py" install "$@"
    ;;
  --help|-h)
    printf '%s\n' 'Usage: ./setup.sh                         # semantic setup, Python 3.12+ or uv' \
                  '       ./setup.sh --standalone --home DIR [--library DIR] [--workspace DIR]  # offline, Python 3.11+'
    exit 0
    ;;
  '') ;;
  *) echo 'Unknown option. Run ./setup.sh --help.' >&2; exit 2 ;;
esac
cd "$root"
if [ ! -x .venv/bin/python ] && command -v uv >/dev/null 2>&1; then
  uv venv --python 3.13 .venv
fi
python=.venv/bin/python
[ -x "$python" ] || python=python3
if ! "$python" -I -B -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
  echo "Semantic setup requires Python 3.12+. Check $python or use ./setup.sh --standalone --home DIR for offline use with Python 3.11+." >&2
  exit 2
fi
if command -v uv >/dev/null 2>&1; then
  uv pip install --python .venv/bin/python -r requirements.txt
else
  [ -x .venv/bin/python ] || python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
.venv/bin/python -B fetch_model.py
if [ -f "$HOME/.skills-manager/skills-manager.db" ]; then
  ./engine doctor
else
  echo 'Semantic runtime ready. Use ./engine doctor --home DIR with an existing installation.'
fi
