#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# Runtime configuration is loaded from .env by app/main.py (python-dotenv).
exec ./venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
