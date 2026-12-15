# Architecture

The Auto Judge is a monorepo with a Next.js frontend and FastAPI backend. Supabase provides authentication and PostgreSQL storage. Redis and Celery provide durable asynchronous submission dispatch and execution. Celery workers run Python submissions in ephemeral Docker containers.

## System Overview

```text
Browser
  |
  | HTTPS
  v
Next.js 16 / React 19
  |                         |
  | bearer-authenticated    | public problem reads
  | backend API calls       v
  v                     Supabase
FastAPI -----------------> PostgreSQL
  |
  | create submission + outbox row
  v
PostgreSQL
  ^
  | poll outbox
Celery Beat -> Redis <-> Celery Worker
                              |
                              | Docker API
                              v
                        Judge container
```

The frontend also has direct Supabase read access for the public problem list. Mutating operations, authenticated profile reads, and submission operations go through FastAPI.

## Components

### Frontend

- Next.js App Router with React and TypeScript
- Tailwind CSS and Radix/Base UI components
- CodeMirror for Python editing
- Zustand for access-token/profile state
- HTTP-only refresh-token cookie managed by Next.js server actions
- WebSocket client for submission progress

Protected frontend routes are represented by `/admin`, `/profile`, `/dashboard`, and `/problems` proxy matching. The proxy checks only for the refresh-token cookie; API authorization is still enforced by FastAPI.

### Backend

- FastAPI application assembled in `app/main.py`
- Pydantic request/response schemas
- SQLModel and SQLAlchemy repositories
- Supabase Python SDK for Auth
- psycopg for PostgreSQL
- Redis for status payloads and Celery broker/backend
- Celery for worker and Beat tasks

The API mounts three route groups:

```text
/api/v1/auth
/api/v1/problems
/api/v1/submission
```

FastAPI startup validates required configuration. In development, database connection failures warn and allow startup to continue; in production, startup fails.

### Data Stores

SQLModel uses public PostgreSQL tables:

| Table | Responsibility |
| --- | --- |
| `users` | Application profile linked to Supabase `auth.users` |
| `problem` | Title, description, difficulty, test cases, and starter code |
| `submission` | User, problem, source code, language, and lifecycle status |
| `result` | Score, execution time, and test/feedback JSON |
| `submission_outbox` | Durable payload and retry metadata for judge dispatch |

Submission and result records use UUID primary keys. A submission has at most one result.

Alembic migrations also create RLS and synchronization policies/triggers where applicable. Supabase Auth remains the source of credentials; `public.users` is the application profile source.

## Authentication

Signup and login use Supabase Auth and return an access token and refresh token. The frontend stores the access token in Zustand and an HTTP-only refresh-token cookie. Protected API calls send the access token as:

```text
Authorization: Bearer <access-token>
```

FastAPI validates the access token through Supabase, loads `public.users`, and checks role dependencies. Supported application roles are `student`, `admin`, and `user`; admin routes require `admin`.

Refresh receives the refresh token in a JSON body and returns a new session. Logout requires an access-token header and refresh-token body, establishes a Supabase session, and signs out locally.

The frontend's `fetchAction` and `clientFetch` paths add bearer authorization and attempt a refresh on failed authenticated requests.

## Problem Management

Public problem data can be read directly from Supabase because the homepage selects only id, title, and difficulty.

Authenticated problem routes support pagination and difficulty filtering. Problem detail includes description, test cases, and starter code. Only admins can create, update, or delete problems.

A problem test case has:

```json
{
  "inputs": [["arg1", "arg2"]],
  "fn_name": "methodName",
  "outputs": ["expected"]
}
```

## Submission Lifecycle

```text
queued/pending
    |
    | worker claims
    v
running
    |
    +--> accepted
    +--> wrong_answer
    +--> runtime_error
    +--> time_limit_exceeded
    +--> system_error
```

1. Authenticated client sends `problem_id`, `code`, and `language`.
2. The API rejects non-Python submissions and empty source code.
3. The API creates a pending submission and one outbox row in one transaction.
4. Celery Beat dispatches the outbox every five seconds.
5. The worker claims the submission atomically by changing pending to running.
6. The worker runs test cases inside a Docker container.
7. The worker stores a terminal result and status.
8. Redis status payload and WebSocket expose progress and completion.

The submission WebSocket requires a signed, one-hour token containing the submission and user IDs. The worker and API validate that the token belongs to the requested submission and user.

## Judge Execution

The judge task currently supports only Python.

Before execution, the worker:

- Pulls or retrieves `JUDGE_IMAGE`, defaulting to `python:3.14-slim`
- Creates a network-disabled container
- Applies a memory limit, Nano CPU limit, PID limit, read-only root filesystem, and tmpfs `/tmp`
- Writes `solution.py` and `runner.py`

The runner instantiates `Solution` and calls the configured function name with each argument list. It reports JSON test details and compares actual values with expected values.

Container and infrastructure failures may be retried by Celery. The infrastructure failure policy marks a submission `system_error` after retries are exhausted.

The root Docker socket is mounted into the worker in both Compose configurations. This gives the worker host-container privileges and therefore requires a trusted host.

## Durable Dispatch and Recovery

Submission dispatch is separate from API request handling:

- `submission_outbox` records the problem test cases.
- Beat dispatches due rows in batches.
- Outbox attempts use exponential backoff up to 300 seconds.
- Stale pending/running submissions are reset or recovered by Beat.
- Repeated exhausted recovery marks submissions `system_error`.

Redis status keys expire after an hour by default and are not a replacement for persisted submission/result state.

## Deployment

### Development Compose

`compose.development.yaml` starts:

- Redis with in-memory persistence
- FastAPI with source mounted and reload enabled
- Celery worker with Docker socket access
- Celery Beat

Redis, API, and ports are bound to localhost or exposed only on the local Compose network.

### Production Compose

`compose.production.yaml` starts the same services with:

- Persistent Redis `appendonly` storage
- Restart policies
- Production environment
- API bound to `127.0.0.1:8000`
- Docker socket access for the worker
- Container health check against `/openapi.json`

The API should sit behind a TLS reverse proxy. Redis and the database credentials should be restricted to the backend network and host.

## Security Model

- Supabase access tokens are verified before protected operations
- Application routes enforce authenticated identity and admin role
- User submission reads and details are scoped unless the role is admin
- Submission socket tokens are HMAC signed and tied to one submission and user
- Refresh tokens are HTTP-only browser cookies
- Judge containers have network disabled and resource limits
- Submission source is stored in PostgreSQL and should be retained according to project policy
- Database, Supabase, and Docker credentials must remain outside source control

## Current Limits

- Only Python execution is implemented
- No Gemini or other AI integration is present
- No hint endpoint or hint budget is implemented
- No leaderboard or analytics endpoint is implemented
- The public problem homepage uses direct Supabase reads rather than the public FastAPI problem route
- The frontend is not included in the Docker Compose stacks
