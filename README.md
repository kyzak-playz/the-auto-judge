# The Auto Judge

The Auto Judge is a full-stack programming problem platform built with Next.js and FastAPI. It supports Supabase-backed authentication, public and authenticated problem APIs, Python submission execution through an isolated Docker container, durable Celery dispatch, and live submission updates over WebSockets.

This repository is a monorepo:

```text
the-auto-judge/
├── apps/frontend/             # Next.js application
├── apps/backend/              # FastAPI, SQLModel, Celery, and Alembic
├── compose.development.yaml   # Local Redis/API/worker/beat stack
├── compose.production.yaml    # Production-style backend stack
├── docs/                      # Architecture and contribution documentation
└── rough/                     # Working notes and documentation task references
```

## Implemented Features

- Supabase signup, login, refresh, logout, and authenticated profile lookup
- Public problem browsing from the frontend Supabase client
- Authenticated problem listing/detail and admin problem create/update/delete
- Python-only code submission
- Docker-based, network-disabled execution with CPU, memory, PID, timeout, and read-only filesystem controls
- Redis-backed Celery task delivery
- Transactional submission outbox dispatch
- Celery Beat recovery for stale submissions
- Submission progress and terminal results through Redis status payloads and WebSockets
- Submission listing/detail restricted to the requesting user unless the user is an admin

AI-generated feedback and hint endpoints are not implemented in the current codebase.

## Technology

| Area | Current implementation |
| --- | --- |
| Frontend | Next.js 16 App Router, React 19, TypeScript, Tailwind CSS 4 |
| Backend | FastAPI, SQLModel, Pydantic, psycopg 3 |
| Auth and database | Supabase Auth and Supabase PostgreSQL |
| Queue | Redis 7 and Celery |
| Judge | Docker SDK, ephemeral containers, Python 3.14 image |
| Migrations | Alembic |
| Package management | pnpm in the frontend, uv in the backend |

## Prerequisites

- Node.js 24.22.x and pnpm 12.15.x
- Python 3.14 and uv 0.13.6 or newer
- Docker with the Docker Compose plugin
- A Supabase project with PostgreSQL and Auth configured
- Access to the host Docker socket for the judge worker

Python versions outside `>=3.14,<3.15` are outside the backend package constraint.

## Local Development

### 1. Configure environment files

Copy the templates:

```bash
cp apps/backend/.env.example apps/backend/.env.local
cp apps/frontend/.env.example apps/frontend/.env.local
```

Backend development values are read from `apps/backend/.env.local`. Required settings are:

- `DATABASE_URI`
- `SUPABASE_URL`
- `SUPABASE_SECRET`
- `SUPABASE_PUBLISHABLE_KEY`

Optional judge settings are documented in [apps/backend/.env.example](apps/backend/.env.example).

Frontend values are:

- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_SB_PUBLISHABLE_KEY`
- `BACKEND_URL`

### 2. Start backend infrastructure

From the repository root:

```bash
docker compose -f compose.development.yaml up --build
```

This starts Redis, the FastAPI API on `127.0.0.1:8000`, a Celery worker, and Celery Beat. The worker mounts `/var/run/docker.sock` and must remain trusted.

### 3. Start the frontend

```bash
cd apps/frontend
pnpm install
pnpm dev
```

The frontend runs at `http://localhost:3000`.

## Backend-only Development

```bash
cd apps/backend
uv sync --frozen
make dev
```

Run migrations and tests:

```bash
cd apps/backend
uv run python -m alembic upgrade head
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

## Frontend-only Development

```bash
cd apps/frontend
pnpm install
pnpm dev
pnpm lint
pnpm format:check
pnpm build
```

## Production Compose

Create `apps/backend/.env` with production values, then run:

```bash
docker compose -f compose.production.yaml up -d --build
```

The API binds to `127.0.0.1:8000`, Redis persists data in the `redis-data` volume, and no source tree is mounted. Put a TLS reverse proxy in front of the API and restrict worker host access.

## API Surface

The OpenAPI schema is available at `http://localhost:8000/openapi.json` while the API is running.

Main route groups:

- `/api/v1/auth`
- `/api/v1/problems`
- `/api/v1/submission`

Submission updates use `ws(s)://.../api/v1/submission/{submission_id}/ws?token=...`.

## Documentation

- [System architecture](docs/architecture.md)
- [Contribution guide](docs/CONTRIBUTING.md)
- [Frontend README](apps/frontend/README.md)
- [Backend README](apps/backend/README.md)

## License

See [LICENSE](LICENSE).
