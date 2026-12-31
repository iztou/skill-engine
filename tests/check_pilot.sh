#!/usr/bin/env bash
# Read the existing pilot. Client processes use test homes and loopback model endpoints.
set -euo pipefail
cd "$(dirname "$0")/.."
python="$PWD/.venv/bin/python"
export PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1
unset SKILL_ENGINE_PROFILE PYTHONOPTIMIZE SHOTS
for item in "$python" dist/skill-engine.pyz .models/mini .console/sources.toml; do
  if [[ ! -e "$item" ]]; then
    printf 'Missing %s. See RELEASE.md for pilot prerequisites.\n' "$item" >&2
    exit 1
  fi
done
for program in codex pi kimi node; do
  command -v "$program" >/dev/null || { echo "Missing $program" >&2; exit 1; }
done
node -e "require('playwright')"
"$python" -B - <<'PY'
from pathlib import Path
from zipfile import ZipFile
from skill_engine.distribution import package_data
with ZipFile(Path("dist/skill-engine.pyz")) as archive:
    payload = {n: archive.read(n) for n in archive.namelist() if n != "__main__.py"}
if payload != package_data():
    raise SystemExit("Build the current dist/skill-engine.pyz before running the pilot")
PY
for script in skill_engine/web/*.js; do node --check "$script"; done
"$python" -B tests/quality_failures.py | cmp - QUALITY_RESULTS.md
"$python" -B -m unittest discover -s tests
"$python" -B tests/quality_eval.py --suite regression --check
"$python" -B tests/test_contract.py --require-mcp
for script in benchmark_updates benchmark_sections replay replay_services replay_console replay_gateway replay_codex replay_trio replay_choice_clients; do
  printf '\nRunning tests/%s.py\n' "$script"
  "$python" -B "tests/$script.py"
done
for script in tests/*_browser.cjs; do
  printf '\nRunning %s\n' "$script"
  node "$script"
done
printf '\nPilot checks passed. Candidate promotion and desktop Hook tests are separate.\n'
