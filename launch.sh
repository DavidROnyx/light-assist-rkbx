#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "${PROJECT_ROOT}"

if [[ ! -x .venv/bin/python ]]; then
  python3.12 -m venv .venv
fi

if [[ ! -x .venv/bin/light-assist-rkbx ]]; then
  .venv/bin/python -m pip install -e .
fi

exec .venv/bin/light-assist-rkbx run "${1:-data}"

