#!/usr/bin/env bash
set -euo pipefail

if [[ -n "${MCTS_DUAL_PYTHON_ACTIVE:-}" && "${MCTS_DUAL_PYTHON_ACTIVE}" != "0" ]]; then
  echo "Error: nested recursive invocation blocked (MCTS_DUAL_PYTHON_ACTIVE=${MCTS_DUAL_PYTHON_ACTIVE})" >&2
  exit 2
fi

REQUIRE_DISTINCT_MINORS=0
REQUIRE_CLEAN_GIT=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --require-distinct-minors)
      REQUIRE_DISTINCT_MINORS=1
      shift
      ;;
    --require-clean-git)
      REQUIRE_CLEAN_GIT=1
      shift
      ;;
    *)
      echo "Usage: $0 [--require-distinct-minors] [--require-clean-git]" >&2
      exit 2
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

export PYTHONDONTWRITEBYTECODE=1
export MCTS_DUAL_PYTHON_ACTIVE=1
export PYTHONPATH="${REPO_ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"

PY_OLD="${PY_OLD:-python3}"
PY_NEW="${PY_NEW:-python3}"

_require_executable_python() {
  local role_label="$1"
  local py_bin="$2"
  if [[ -z "${py_bin}" ]]; then
    echo "Error: ${role_label} interpreter path is empty" >&2
    exit 1
  fi
  if [[ "${py_bin}" == */* ]]; then
    if [[ ! -f "${py_bin}" || ! -x "${py_bin}" ]]; then
      echo "Error: ${role_label} interpreter is not executable: ${py_bin}" >&2
      exit 1
    fi
  else
    if ! command -v "${py_bin}" >/dev/null 2>&1; then
      echo "Error: ${role_label} interpreter not found in PATH: ${py_bin}" >&2
      exit 1
    fi
  fi
}

_probe_python_version() {
  local role_label="$1"
  local py_bin="$2"
  local probe_out=""
  if ! probe_out="$("${py_bin}" -c 'import sys; v = sys.version_info; print(f"{v[0]} {v[1]} {v[2]} {tuple(v)}")')"; then
    echo "Error: failed to query sys.version_info from ${role_label}: ${py_bin}" >&2
    exit 1
  fi
  local major="" minor="" micro="" version_tuple=""
  read -r major minor micro version_tuple <<< "${probe_out}"
  if [[ ! "${major}" =~ ^[0-9]+$ || ! "${minor}" =~ ^[0-9]+$ ]]; then
    echo "Error: invalid sys.version_info output from ${role_label} (${py_bin}): ${probe_out}" >&2
    exit 1
  fi
  echo "[dual-python] ${role_label} (${py_bin}): ${major}.${minor}.${micro} sys.version_info=${version_tuple}"
  if (( major < 3 || (major == 3 && minor < 9) )); then
    echo "Error: ${role_label} (${py_bin}) version ${major}.${minor}.${micro} is below required Python 3.9" >&2
    exit 1
  fi
  PROBE_MAJOR="${major}"
  PROBE_MINOR="${minor}"
}

_run_suite_for_interpreter() {
  local role_label="$1"
  local py_bin="$2"
  echo "[dual-python] Running unittest suite with ${role_label} (${py_bin})"
  "${py_bin}" -m unittest discover -s tests -v
  echo "[dual-python] Running scripts/verify_arch.py with ${role_label} (${py_bin})"
  if [[ "${REQUIRE_CLEAN_GIT}" -eq 1 ]]; then
    "${py_bin}" scripts/verify_arch.py --all --require-clean-git
  else
    "${py_bin}" scripts/verify_arch.py --all
  fi
}

_require_executable_python "PY_OLD" "${PY_OLD}"
_require_executable_python "PY_NEW" "${PY_NEW}"

PROBE_MAJOR=""
PROBE_MINOR=""
_probe_python_version "PY_OLD" "${PY_OLD}"
OLD_MAJOR="${PROBE_MAJOR}"
OLD_MINOR="${PROBE_MINOR}"

_probe_python_version "PY_NEW" "${PY_NEW}"
NEW_MAJOR="${PROBE_MAJOR}"
NEW_MINOR="${PROBE_MINOR}"

if [[ "${REQUIRE_DISTINCT_MINORS}" -eq 1 && "${OLD_MAJOR}.${OLD_MINOR}" == "${NEW_MAJOR}.${NEW_MINOR}" ]]; then
  echo "Error: --require-distinct-minors rejected identical minor versions (${OLD_MAJOR}.${OLD_MINOR} == ${NEW_MAJOR}.${NEW_MINOR})" >&2
  exit 1
fi

_run_suite_for_interpreter "PY_OLD" "${PY_OLD}"
_run_suite_for_interpreter "PY_NEW" "${PY_NEW}"
