# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is **数字同事平台** (Digital Colleague Platform): a FastAPI + React management layer that wraps **[CoPaw](https://github.com/agentscope-ai/CoPaw)** (an AgentScope-based personal AI assistant). The platform handles multi-user auth, workspaces, templates, skills/MCPs, and channels; actual inference and agent execution are delegated to CoPaw.

## Repository Layout

- `backend/` — FastAPI app (business logic, auth, DB migrations, CoPaw proxy).
- `frontend/` — React 18 + Vite 6 + Ant Design 5 SPA (`digital-colleague-frontend`).
- `CoPaw/` — Python package for the CoPaw AI assistant engine (agents, tools, channels, memory, providers).
- `scripts/` — Shell scripts for init, start, stop, restart.
- `nginx/` — Nginx configuration template.

## Common Commands

### Backend

```bash
# Start (creates venv if missing, runs uvicorn on port 8000)
bash scripts/start.sh        # foreground
bash scripts/start.sh -d     # background

# Stop background server
bash scripts/stop.sh

# First-time setup (generates .env, creates MySQL DB, runs alembic, builds frontend, configures nginx)
bash scripts/init.sh
```

Inside `backend/`:

```bash
cd backend
source venv/bin/activate
alembic upgrade head           # run migrations
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev      # Vite dev server on 0.0.0.0:5173, proxies /api to localhost:8000
npm run build    # tsc + vite build -> dist/
npm run lint     # eslint
```

### CoPaw (subproject)

```bash
cd CoPaw
pip install -e ".[dev]"

# Run tests
pytest                          # all tests
pytest -m "not slow"           # exclude slow tests
pytest tests/unit/workspace/test_workspace.py  # specific file
pytest -k "test_name_pattern"  # pattern match

# Format / lint
pre-commit run --all-files
pre-commit run --files src/copaw/cli/main.py
```

## High-Level Architecture

### Data Flow

```
Browser  <--->  FastAPI backend  <--->  CoPaw engine (port 8088)
```

The backend is **the single point of control** for tenant data and permissions; CoPaw is **the execution engine** for AI/agent tasks. On startup, `backend/app/main.py` initializes a `CoPawApiClient` and syncs all configured models into CoPaw.

### Backend (`backend/app/`)

- `main.py` — Lifespan: connect Redis, init `CoPawApiClient`, sync models to CoPaw.
- `config.py` — Pydantic-settings loading from `.env`. Required fields: `JWT_SECRET_KEY`, `AES_ENCRYPTION_KEY`, `MYSQL_*`, `REDIS_URL`, `COPAW_BASE_URL`.
- `api/v1/__init__.py` — Router hierarchy:
  - `/api/v1/auth` — login/refresh/IDTrust OAuth2.
  - `/api/v1/admin/*` — templates, users, departments, models, skills, MCPs, reviews, sandbox.
  - `/api/v1/user/*` — plaza, workspaces, chat, sessions, workspace config/skills/MCPs/channels/crons/memory/files/models.
  - `internal`, `internal_scheduled_tasks` — internal/scheduling endpoints.
- `services/copaw_client.py` — `CoPawApiClient` is the **only** backend→CoPaw gateway. It maintains two `httpx.AsyncClient`s: one normal (30s timeout) and one `_stream_client` with no read timeout for SSE chat streaming.
- `models/` — SQLAlchemy 2 async models: `User`, `Workspace`, `Template`, `Skill`, `MCP`, `ModelProvider`, `ScheduledTask`, `Review`, etc.
- `alembic/` — Database migrations.

### Frontend (`frontend/src/`)

- `router/index.tsx` — `AuthGuard` + `RoleGuard`. `/admin/*` for admins, `/user/*` for users+admins.
- Layouts: `AdminLayout`, `UserLayout`, `ChatLayout`, `WorkspaceLayout`.
- `pages/user/WorkspaceDetail/` — Workspace sub-pages (chat, skills, MCPs, channels, config, memory, models, sessions, files, crons) that mirror CoPaw capabilities.
- State: Zustand stores in `stores/` (`authStore`, `workspaceStore`, `appStore`).
- API layer: `api/modules/` split by `admin/` and `user/`.

### CoPaw (`CoPaw/src/copaw/`)

- `app/runner/runner.py` — `AgentRunner` extends `agentscope_runtime.engine.runner.Runner`. Handles agent queries, lazy sandbox initialization (Docker container per workspace with TTL expiry), tool-guard approvals, session state load/save.
- `agents/react_agent.py` — Core `CoPawAgent` implementation.
- `security/tool_guard/` — Dangerous command interception and approval workflow.
- `providers/` — LLM provider implementations (OpenAI, Anthropic, Gemini, Ollama, Kimi, etc.).
- `app/channels/` — Chat channel integrations (DingTalk, Feishu, Discord, QQ, Telegram, WeChat, etc.).
- `agents/skills/` — Built-in skill implementations.
- `config/context.py` — Thread-local context for current sandbox, agent ID, etc.

## Environment & Configuration

- `.env` at repo root is copied into `backend/.env` during `scripts/init.sh`. Backend loads from its local `.env`.
- `COPAW_BASE_URL` defaults to `http://127.0.0.1:8088` in `.env` and `http://copaw:8088` in `config.py` fallback.
- CoPaw sandbox is controlled by `COPAW_SANDBOX_ENABLED` (1/true enables Docker sandbox per workspace).
- `COPAW_SANDBOX_TTL` defaults to 300s (idle container cleanup).

## Testing

- **Backend**: there is no dedicated backend test suite inside `backend/`; validation is through CoPaw tests and manual/API testing.
- **CoPaw**: tests live in `CoPaw/tests/` (pytest). Use `pytest -m "not slow"` for a fast run.
- **Frontend**: no test script configured in `package.json`; lint with `npm run lint`.

## Notable Conventions

- Backend line-length target is 79 for Black/Flake8 (see `CoPaw/.pre-commit-config.yaml`).
- Frontend uses `@/` path alias mapping to `frontend/src/`.
- When modifying `backend/` code, run `alembic revision --autogenerate -m "msg"` if models change.
- CoPaw frontend (console) lives inside `CoPaw/console/`, but the **platform frontend** is `frontend/`; do not confuse the two.
