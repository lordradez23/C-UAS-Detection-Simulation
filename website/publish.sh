#!/usr/bin/env bash
# Builds the whole website on Vercel, which runs this at every publication.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv > /dev/null; then
  python3 -m venv /tmp/uv
  /tmp/uv/bin/pip install --quiet uv
  export PATH="/tmp/uv/bin:$PATH"
fi

uv run --locked --no-dev python website/prepare.py
npm run build --prefix website
