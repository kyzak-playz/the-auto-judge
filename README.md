# The Auto Judge ⚖️

**An Intelligent Code Evaluation Platform**

> Developed as a final-year project for the Bachelor of Computer Applications (BCA) program.

**The Auto Judge** is a scalable, asynchronous platform that securely executes student code submissions, scores them against predefined test cases, and delivers structured AI-driven feedback and contextual hints via the Gemini API — all without blocking the API or exposing the host system.

---

## 🚀 Features

| Feature                      | Description                                                                                                               |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| **Secure Sandbox Execution** | Untrusted code runs inside ephemeral, network-isolated Docker containers with strict CPU, memory, and time limits         |
| **Asynchronous Processing**  | Submissions are queued via Redis and processed by Celery workers, keeping the API non-blocking and horizontally scalable  |
| **AI-Powered Feedback**      | Gemini API provides structured code reviews, time-complexity analysis, and contextual hints without spoiling the solution |
| **Hint System**              | Students can request contextual hints per submission; hint usage is tracked and limited per submission                    |
| **Role-Based Access**        | Students submit and view results; Admins/Teachers manage problems, test cases, and review performance reports             |
| **Robust Authentication**    | HTTP-Only cookies issued by FastAPI; hybrid bearer + refresh-cookie flow is deferred                                      |
| **Responsive UI**            | Modern, accessible interface built with Next.js, Tailwind CSS, and shadcn/ui components                                   |

---

## 💻 Technology Stack

| Layer                | Technology                                                         |
| -------------------- | ------------------------------------------------------------------ |
| **Frontend**         | Next.js (App Router), React, TypeScript, Tailwind CSS, shadcn/ui   |
| **Backend**          | FastAPI (Python), SQLModel, psycopg3 (`psycopg[binary,pool]`)      |
| **Task Queue**       | Celery + Redis                                                     |
| **Execution Engine** | Docker isolated sandbox containers                                 |
| **Database**         | Supabase PostgreSQL (+ pgvector for future semantic search)        |
| **Auth**             | Supabase Python SDK (backend) + HttpOnly refresh-token cookie flow |
| **AI Integration**   | Google Gemini API                                                  |
| **Frontend Hosting** | Vercel CDN                                                         |
| **Backend Hosting**  | Dedicated VPS                                                      |

---

## 🏗️ Architecture

The system follows an **async, event-driven architecture** on a dedicated VPS, with the frontend served globally via Vercel's CDN.

```
User Device → Vercel (Next.js) → FastAPI → Redis/Celery → Docker Sandbox
												 ↓                         ↓
									 Supabase (PostgreSQL)      Gemini API (AI Feedback)
```

See [docs/architecture.md](docs/architecture.md) for the full design breakdown, including DFD Level 0, DFD Level 1, ERD, deployment diagram, and security decisions.

---

## 📂 Project Structure

This project is a **monorepo** separating the stateless frontend from the stateful backend execution environment.

```text
the-auto-judge/
├── apps/
│   ├── frontend/       # Next.js UI — deployed via Vercel
│   └── backend/        # FastAPI gateway & API endpoints — deployed via VPS
├── compose.development.yaml  # Local backend stack with source mounts and reload
├── compose.production.yaml   # Production backend stack
├── docker/             # Dockerfiles for isolated execution sandboxes
├── docs/               # Architecture docs, DFD & ERD diagrams
│   ├── architecture.md
│   ├── CONTRIBUTING.md
│   └── diagrams/
└── README.md
```

---

## 🛠️ Getting Started

This root README covers the shared project setup and local development flow. Detailed service-specific setup should live with each app so frontend and backend instructions can evolve independently.

### Prerequisites

Install these before working locally:

- Node.js and npm
- Python 3.11+
- Docker
- Docker Compose
- A Supabase project
- A Gemini API key

### Basic Setup

1. Clone the repository:
   ```bash
   git clone https://github.com/kyzak-playz/the-auto-judge.git
   cd the-auto-judge
   ```
2. Prepare environment variables for both services:
   - frontend variables: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_SB_PUBLISHABLE_KEY` and `BACKEND_URL`.
   - backend variables: `DATABASE_URI`, `SUPABASE_URL`, `SUPABASE_SECRET`, `SUPABASE_PUBLISHABLE_KEY`, and app/runtime settings
   - development backend file: `apps/backend/.env.local`
   - production backend file: `apps/backend/.env` (keep secrets out of version control)
3. Make sure Docker is running before starting the backend stack with Docker Compose.
4. Use app-level package managers:
   - frontend (`apps/frontend`) uses `pnpm`
   - backend (`apps/backend`) will use `uv`
   - backend local dev helper: `make -C apps/backend dev`

### Local Development Flow

Use this order when running the system locally:

1. Start the backend services with Docker Compose from the repo root:
   ```bash
   docker compose -f compose.development.yaml up --build
   ```
2. Start the Next.js frontend locally

The Compose stack starts Redis, the FastAPI backend, the Celery worker, and Celery beat for outbox dispatch and stale-submission recovery. It keeps backend code mounted for live reload and reads backend configuration from `apps/backend/.env.local`.

### Production Deployment

Create `apps/backend/.env` with the production backend settings, then start the production stack from the repository root:

```bash
docker compose -f compose.production.yaml up -d --build
```

The production stack does not mount source code, requires the production env file, persists Redis data, and binds the API to localhost for a host-level reverse proxy. The judge worker still needs access to the Docker socket to launch isolated execution containers; run it on a dedicated, trusted host.

---

## 🤝 Contributing

Contributions are welcome! Please read [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) for branching conventions, commit message format, PR guidelines, and code style expectations before opening a PR.

---

## 📄 License

This project is licensed under the terms of the [LICENSE](LICENSE) file in the root of this repository.
