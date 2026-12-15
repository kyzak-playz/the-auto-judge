# Backend App

The backend is a FastAPI application with SQLModel models, Alembic migrations, Supabase Auth integration, Redis/Celery task processing, and Docker-based Python submission execution.

## Requirements

- Python 3.14
- uv 0.13.6 or newer
- PostgreSQL/Supabase
- Redis
- Docker

## Setup

```bash
cd apps/backend
cp .env.example .env.local
uv sync --frozen
make dev
```

The direct development command is equivalent to:

```bash
uv run uvicorn app.main:app --reload
```

The API opens on `http://127.0.0.1:8000` with interactive docs from FastAPI.

## Environment

Required:

```env
APP_ENV=development
DATABASE_URI=postgresql://...
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SECRET=<backend-secret>
SUPABASE_PUBLISHABLE_KEY=<publishable-key>
REDIS_URL=redis://redis:6379/0
```

Docker development Compose overrides `REDIS_URL` to reach the Redis service. Judge variables control the isolated execution environment:

| Variable | Default |
| --- | --- |
| `JUDGE_IMAGE` | `python:3.14-slim` |
| `JUDGE_PULL_IMAGE` | `true` |
| `JUDGE_TIMEOUT_SECONDS` | `10` |
| `JUDGE_MEMORY_LIMIT` | `128m` |
| `JUDGE_NANO_CPUS` | `1000000000` |
| `JUDGE_PIDS_LIMIT` | `64` |
| `JUDGE_STATUS_TTL_SECONDS` | `3600` |
| `SUBMISSION_STALE_AFTER_SECONDS` | `900` |
| `SUBMISSION_MAX_RECOVERIES` | `3` |

Keep `SUPABASE_SECRET` and database credentials out of source control.

## Source Layout

```text
app/
├── api/v1/          # FastAPI routers
├── core/            # settings, database, dependencies, Redis, Supabase
├── models/          # SQLModel tables
├── repository/      # database queries and writes
├── schemas/         # Pydantic request/response models
├── services/        # application workflows
├── types/           # test-case types
├── workers/         # Celery app and judge tasks
├── exceptions.py    # normalized HTTP error handlers
└── main.py          # application assembly
```

## API Routes

Authentication:

- `POST /api/v1/auth/signup`
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/refresh`
- `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`

Problems:

- `GET /api/v1/problems/`
- `GET /api/v1/problems/{problem_id}`
- `POST /api/v1/problems/` — admin
- `PATCH /api/v1/problems/{problem_id}` — admin
- `DELETE /api/v1/problems/{problem_id}` — admin

Submissions:

- `POST /api/v1/submission/` — authenticated
- `GET /api/v1/submission/` — user's submissions
- `GET /api/v1/submission/{submission_id}` — owner or admin
- `WS /api/v1/submission/{submission_id}/ws?token=...`

Only Python submissions are accepted.

## Submission Flow

1. The API validates the problem and source code.
2. A submission and its JSON test-case payload are committed together with a `submission_outbox` row.
3. Celery Beat dispatches due outbox rows to `judge_submission`.
4. The worker claims the submission, starts a network-disabled container, and writes `solution.py` and a generated runner into `/tmp`.
5. The runner executes `Solution().<fn_name>(*args)` for each test input.
6. The worker persists accepted, wrong-answer, runtime-error, time-limit, or system-error state and test feedback.
7. Redis exposes transient progress/status and the WebSocket sends updates until terminal completion.

## Models and Migrations

SQLModel tables are in `app/models/`. The important tables are:

- `users`
- `problem`
- `submission`
- `result`
- `submission_outbox`

Public `users.id` is linked to `auth.users.id`, and migrations add signup/delete synchronization triggers.

Commands:

```bash
uv run python -m alembic revision -m "describe change"
uv run python -m alembic upgrade head
uv run python -m alembic downgrade -1
```

## Docker Compose

Development:

```bash
docker compose -f ../../compose.development.yaml up --build
```

Production:

```bash
docker compose -f ../../compose.production.yaml up -d --build
```

The Compose worker runs as root inside the container to access the Docker socket. Docker socket access is effectively host-root-equivalent and should be restricted to a trusted dedicated host.

## Tests and Lint

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```
