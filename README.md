# Comfort Plus Laundry app

Counter, production, collection, cash-up and reports for Comfort Plus Laundry (UAE).
Backend: Django REST + PostgreSQL in `api/`. Frontend: React + Vite + TypeScript in `client/`.

## Start here

- Working rules for people and AI agents: [AGENTS.md](AGENTS.md)
- Code standards: [docs/engineering/STANDARDS.md](docs/engineering/STANDARDS.md)
- How changes flow to live: [docs/engineering/TEAM-WORKFLOW.md](docs/engineering/TEAM-WORKFLOW.md)
- Decisions: [docs/decisions/](docs/decisions/)

## Run locally

```bash
# backend
cd api
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DJANGO_SECRET_KEY=dev DJANGO_DEBUG=True DB_HOST=localhost DB_PASSWORD=...   # PostgreSQL 16
python manage.py migrate && python manage.py runserver

# frontend
cd client
npm ci && npm run dev
```

## Checks (same as CI)

Run from the repo root.

```bash
# backend
(cd api && ruff check --select E9,F63,F7,F82 . && python manage.py check && python manage.py makemigrations --check --dry-run && python manage.py test)

# frontend
(cd client && npm run lint && npm run build)
```