# Frontend App

The frontend is a Next.js 16 App Router application using React 19 and TypeScript. It provides public problem browsing, authentication UI, problem administration, submission creation, submission history, and submission result views.

## Requirements

- Node.js 24.22.x
- pnpm 12.15.x

The versions are enforced by the `engines` field in [package.json](package.json).

## Setup

```bash
cd apps/frontend
pnpm install
cp .env.example .env.local
```

Configure:

```env
NEXT_PUBLIC_SUPABASE_URL=https://<project-ref>.supabase.co
NEXT_PUBLIC_SUPABASE_SB_PUBLISHABLE_KEY=sb_publishable_<publishable-key>
BACKEND_URL=http://localhost:8000
```

`BACKEND_URL` is used by server actions and must point to the FastAPI API. It is not a browser-exposed public configuration variable.

## Run and Validate

```bash
pnpm dev
pnpm lint
pnpm format:check
pnpm build
pnpm start
```

The development server listens on `http://localhost:3000`.

## Application Structure

- `src/app/` — App Router pages and layouts
- `src/components/home/` — public landing-page components
- `src/components/shared/` — navigation, footer, auth UI, profile, and problem cards
- `src/components/problem/` — CodeMirror editor integration
- `src/components/wrapper/AuthGuard.tsx` — restores and guards client authentication state
- `src/actions/` — backend server actions for auth and authenticated API calls
- `src/hooks/` — auth and client-fetch hooks
- `src/lib/` — Supabase and authenticated fetch helpers
- `src/store/` — Zustand authentication state
- `src/types/` and `src/schema/` — response and form types

## Public and Authenticated Data

The home page uses `src/lib/supabase.ts` to query public rows directly from Supabase. This read is intentionally limited to public problem fields.

Authenticated operations call `BACKEND_URL` through server actions or `clientFetch`. The access token is held in client state and sent as a bearer token. A refresh token is stored in an HTTP-only `refresh_token` cookie and used to refresh sessions.

The Next.js proxy redirects requests under the configured `/admin`, `/profile`, `/dashboard`, and `/problems` matchers when no refresh cookie is present.

## Routes

| Route | Purpose |
| --- | --- |
| `/` | Landing page and public problem list |
| `/problems` | Authenticated problem browser |
| `/problems/[problemid]` | Problem detail, starter code, and submission |
| `/submissions` | Current user's submission history |
| `/submissions/[id]` | Submission detail and test results |
| `/admin/create` | Create a problem; requires the admin role |
| `/admin/edit` | Edit or delete a problem; requires the admin role |

## Submission Updates

After submission creation, the frontend receives a short-lived socket token from the backend. It opens:

```text
ws(s)://<backend>/api/v1/submission/<submission-id>/ws?token=<socket-token>
```

The page consumes JSON status payloads containing progress, terminal status, test totals, test details, execution time, and messages.
