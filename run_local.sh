#!/usr/bin/env bash
# Starts API (8000) and web (3000) for local development.
set -e
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
(cd backend && python -m uvicorn app.main:app --port 8000 --reload) &
(cd frontend && npm run dev) &
wait
