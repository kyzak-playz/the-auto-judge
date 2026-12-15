# Contributing

Contributions to the frontend, backend, migrations, tests, and documentation are welcome.

## Development Setup

Prerequisites:

- Node.js 24.22.x and pnpm 12.15.x
- Python 3.14 and uv 0.13.6 or newer
- Docker and Docker Compose
- A Supabase project

Start with:

```bash
git clone https://github.com/kyzak-playz/the-auto-judge.git
cd the-auto-judge
cp apps/backend/.env.example apps/backend/.env.local
cp apps/frontend/.env.example apps/frontend/.env.local
docker compose -f compose.development.yaml up --build
cd apps/frontend
pnpm install
pnpm dev
```

Never commit real Supabase, database, or refresh-token credentials.

## Repository Layout

```text
apps/frontend/src/app/       Next.js routes
apps/frontend/src/components UI components
apps/frontend/src/actions/   server actions
apps/frontend/src/lib/       shared fetch and Supabase clients
apps/backend/app/api/v1/     FastAPI routers
apps/backend/app/models/     SQLModel tables
apps/backend/app/repository/ database operations
apps/backend/app/services/   application workflows
apps/backend/app/workers/    Celery tasks
apps/backend/tests/          pytest suite
docs/                        permanent documentation
rough/                       working notes
```

## Branch and Commit Workflow

Create a focused branch from `main`:

```text
feature/<short-description>
fix/<short-description>
docs/<short-description>
refactor/<short-description>
test/<short-description>
chore/<short-description>
```

Use imperative commit summaries:

```text
feat: add submission status filter
fix: recover stale judge tasks
docs: update backend setup
test: cover submission retry behavior
```

Do not commit directly to `main`. Open a pull request with a summary, testing performed, and any migration or environment changes.

## Frontend Guidelines

- Use Next.js App Router conventions under `apps/frontend/src/app`.
- Use TypeScript and functional React components.
- Use the existing Zustand auth store for session state.
- Use `clientFetch` for authenticated API calls.
- Use Tailwind utility classes with the existing visual conventions.
- Keep public direct-Supabase reads limited to fields allowed by RLS.
- Run checks before committing:

```bash
cd apps/frontend
pnpm lint
pnpm format:check
pnpm build
```

Use Prettier for formatting:

```bash
pnpm format
```

## Backend Guidelines

- Keep route handlers thin and place workflows in services.
- Keep database operations in repositories.
- Use Pydantic schemas for request and response data.
- Use FastAPI dependencies for authentication and role enforcement.
- Add or update type hints and handle FastAPI/SQLAlchemy exceptions consistently.
- Use `uv` rather than direct global Python package installation.

Run checks before committing:

```bash
cd apps/backend
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

## Database Changes

Use Alembic for schema changes:

```bash
cd apps/backend
uv run python -m alembic revision -m "describe change"
uv run python -m alembic upgrade head
```

Review migrations for:

- Supabase `auth.users` dependencies
- Enum additions
- RLS policies
- Foreign-key behavior
- Existing-row backfills
- Reversible downgrade behavior

Do not hand-edit an applied migration unless the project explicitly resets or replaces that revision.

## Testing

Backend tests are pytest-based and cover API routes, auth, middleware, repositories, services, migrations, and worker behavior.

Add or update tests for:

- New route behavior
- Authorization and role restrictions
- Submission state transitions
- Outbox dispatch and stale recovery
- Pydantic validation
- Migration changes

Run the smallest relevant test first:

```bash
cd apps/backend
uv run pytest tests/services/test_submission_flow.py
```

Then run the full backend suite when the change affects shared behavior.

## Judge Changes

Because the judge worker has Docker socket access:

- Keep containers network-disabled
- Preserve CPU, memory, PID, timeout, and filesystem limits
- Never execute host shell commands with submission text
- Clean up containers on success and failure
- Add tests for status transitions and infrastructure retries

## Documentation

Update documentation when setup, routes, models, or architecture change:

- Root [README](../README.md) for repository-wide setup
- [Architecture](architecture.md) for system behavior
- [Frontend README](../apps/frontend/README.md) for frontend workflows
- [Backend README](../apps/backend/README.md) for API, worker, and migration workflows

Do not edit `docs/diagrams/*`; diagrams are retained as historical context.

## Pull Request Checklist

- [ ] Code follows the existing frontend/backend structure
- [ ] No secrets or local environment files are included
- [ ] Authorization is tested for protected routes
- [ ] Database migrations have been exercised
- [ ] Frontend or backend checks have passed
- [ ] Documentation matches changed behavior
- [ ] Docker socket and judge security impact is considered
