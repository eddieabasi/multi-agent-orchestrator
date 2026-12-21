# Multi-Agent Orchestrator

Supervisor-led MVP that turns a campaign goal into a routed workflow across discovery, negotiation, creative, and decision agents. The supervisor decomposes the goal, persists state, and hands work off with MCP-style tool calls and A2A-style task messages. Runs can finish autonomously or pause at a human review checkpoint before allocation.

Local development does not need GCP credentials. The default backends are an in-process event bus and a SQLite state store. Those stand in for Pub/Sub and Cloud SQL until you choose to deploy.

## Architecture

```text
Client
  -> FastAPI  POST /workflows
      -> Supervisor
          -> Planner (mock locally, Vertex AI Gemini in production)
          -> Router
          -> Discovery agent   (MCP tools/call)
          -> Negotiation agent (A2A task)
          -> Creative agent    (MCP tools/call)
          -> Decision agent    (A2A task)
      -> State store (SQLite locally, Cloud SQL in production)
      -> Event bus  (in-process locally, Pub/Sub in production)
```

Default plan:

1. `discover` — discovery agent, MCP `discover_inventory`
2. `negotiate` — negotiation agent, A2A `negotiate_terms`
3. `create` — creative agent, MCP `generate_creative`
4. `decide` — decision agent, A2A `decide_allocation`

When `require_review` is true, the supervisor stops after creative work and waits for `POST /workflows/{id}/approve` before decisioning.

If negotiation returns a counter above the budget, the planner resolves the conflict. A counter within 25 percent of the budget is accepted. A larger gap fails the workflow.

Handoffs are logged and stored on the workflow. Each handoff records the source agent, destination agent, protocol, and envelope.

## Local setup

Requirements: Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
cd multi-agent-orchestrator
cp .env.example .env
uv sync --group dev
uv run pytest
uv run uvicorn app.main:app --host 127.0.0.1 --port 8080
```

The service listens on `http://127.0.0.1:8080`. `GET /health` reports `event_bus=inprocess`, `state_store=sqlite`, and `gemini=mock`.

## Example workflow

Start an autonomous campaign:

```bash
curl -sS -X POST http://127.0.0.1:8080/workflows \
  -H 'content-type: application/json' \
  -d @data/sample_goal.json
```

Check state:

```bash
curl -sS http://127.0.0.1:8080/workflows/<workflow-id>
```

Start a workflow that pauses before allocation:

```bash
curl -sS -X POST http://127.0.0.1:8080/workflows \
  -H 'content-type: application/json' \
  -d '{"goal":"Launch a Q1 trail-running shoe campaign with a human checkpoint before allocation","require_review":true,"budget_cpm":12.0}'
```

Approve the checkpoint:

```bash
curl -sS -X POST http://127.0.0.1:8080/workflows/<workflow-id>/approve \
  -H 'content-type: application/json' \
  -d '{"approved":true,"reviewer":"campaign-lead","note":"Ship it"}'
```

Cloud Run Job entrypoint, still local by default:

```bash
WORKFLOW_GOAL="Launch a Q1 trail-running shoe campaign for outdoor publishers" \
  uv run python -m app.job
```

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness and backend mode |
| `POST` | `/workflows` | Start a workflow |
| `GET` | `/workflows/{id}` | Read status, tasks, handoffs, and outputs |
| `POST` | `/workflows/{id}/approve` | Resolve a human review checkpoint |

`POST /workflows` accepts `goal`, `require_review`, `budget_cpm`, and `context`. The local supervisor runs the workflow until it completes, fails, or pauses for review, then returns the current state.

## Local versus production eventing

| Concern | Local default | Production option |
| --- | --- | --- |
| Events | `EVENT_BUS=inprocess` | `EVENT_BUS=pubsub` |
| State | `STATE_STORE=sqlite` | `STATE_STORE=cloudsql` with `DATABASE_URL` |
| Planner | `GEMINI_MODE=mock` | `GEMINI_MODE=vertex` |
| Secrets | Environment variables | `USE_SECRET_MANAGER=true` |

Leave the local defaults in place unless the process has GCP credentials and the `gcp` extra installed:

```bash
uv sync --group dev --extra gcp
```

Production eventing publishes JSON payloads to Pub/Sub topics named `{PUBSUB_TOPIC_PREFIX}-{topic-with-hyphens}`, for example `orchestrator-agent-handoff`. The local bus keeps the same topic names in process and records them on the workflow.

## Configuration

See `.env.example`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `EVENT_BUS` | `inprocess` | `inprocess` or `pubsub` |
| `STATE_STORE` | `sqlite` | `sqlite` or `cloudsql` |
| `SQLITE_PATH` | `./data/orchestrator.db` | Local state file |
| `DATABASE_URL` | empty | Cloud SQL PostgreSQL URL |
| `GEMINI_MODE` | `mock` | `mock` or `vertex` |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Vertex model id |
| `GOOGLE_CLOUD_PROJECT` | empty | Required for Vertex, Pub/Sub, and Secret Manager |
| `GOOGLE_CLOUD_LOCATION` | `us-central1` | Vertex location |
| `USE_SECRET_MANAGER` | `false` | Read missing secrets from Secret Manager |
| `MAX_CONTEXT_CHARS` | `4000` | Planner prompt budget |

`app/secrets.py` reads an environment variable first. Secret Manager is used only when the variable is absent and `USE_SECRET_MANAGER=true`.

## Tests

```bash
uv run pytest
```

Coverage includes task decomposition, routing, explicit state transitions, MCP and A2A handoff envelopes, SQLite persistence, an autonomous storyboard, a review checkpoint, conflict resolution, and the HTTP API. Fixtures live in `tests/fixtures/`.

GitHub Actions runs the same pytest suite on push and pull request.

## GCP deployment

The commands below are documentation. They create billable resources. Do not run them unless you intend to provision a project.

Enable APIs:

```bash
gcloud services enable \
  run.googleapis.com \
  sqladmin.googleapis.com \
  pubsub.googleapis.com \
  secretmanager.googleapis.com \
  aiplatform.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com
```

Artifact Registry, Cloud SQL, Pub/Sub, and a secret:

```bash
gcloud artifacts repositories create agents \
  --repository-format=docker \
  --location=us-central1

gcloud sql instances create orchestrator-sql \
  --database-version=POSTGRES_16 \
  --tier=db-f1-micro \
  --region=us-central1

gcloud sql databases create orchestrator --instance=orchestrator-sql

gcloud pubsub topics create orchestrator-agent-handoff
gcloud pubsub topics create orchestrator-workflow-completed
gcloud pubsub topics create orchestrator-workflow-failed

printf '%s' 'postgresql://USER:PASSWORD@/orchestrator?host=/cloudsql/PROJECT:us-central1:orchestrator-sql' \
  | gcloud secrets create orchestrator-database-url --data-file=-
```

Build and deploy with the sample Cloud Build file after substituting project values:

```bash
gcloud builds submit --config cloudbuild.yaml
```

Cloud Run service and job, if you deploy outside Cloud Build:

```bash
gcloud run deploy multi-agent-orchestrator \
  --image=us-central1-docker.pkg.dev/PROJECT/agents/multi-agent-orchestrator:TAG \
  --region=us-central1 \
  --no-allow-unauthenticated \
  --add-cloudsql-instances=PROJECT:us-central1:orchestrator-sql \
  --set-env-vars=APP_ENV=production,EVENT_BUS=pubsub,STATE_STORE=cloudsql,GEMINI_MODE=vertex,USE_SECRET_MANAGER=true,GOOGLE_CLOUD_PROJECT=PROJECT \
  --set-secrets=DATABASE_URL=orchestrator-database-url:latest

gcloud run jobs deploy multi-agent-orchestrator-job \
  --image=us-central1-docker.pkg.dev/PROJECT/agents/multi-agent-orchestrator-job:TAG \
  --region=us-central1 \
  --set-env-vars=WORKFLOW_GOAL="Launch a Q1 trail-running shoe campaign for outdoor publishers",EVENT_BUS=pubsub,STATE_STORE=cloudsql,GEMINI_MODE=vertex,GOOGLE_CLOUD_PROJECT=PROJECT
```

### IAM roles

Grant these to the Cloud Run runtime service account:

- `roles/cloudsql.client` — connect to Cloud SQL
- `roles/pubsub.publisher` — publish handoff and workflow events
- `roles/pubsub.subscriber` — consume events if a worker subscription is added
- `roles/secretmanager.secretAccessor` — read `DATABASE_URL` and other secrets
- `roles/aiplatform.user` — call Vertex AI Gemini

The deployer needs `roles/run.admin`, `roles/iam.serviceAccountUser`, and `roles/artifactregistry.writer`. Callers of a private Cloud Run service need `roles/run.invoker`.

## Contribution workflow

1. Keep `main` as the scaffold and integration branch.
2. Create a feature branch for each change.
3. Use conventional commits, starting from `chore: initial project scaffold`.
4. Run `uv run pytest` before opening a pull request.
5. Open a pull request. Do not merge from an automation branch unless a maintainer asks for it.

## Project layout

```text
app/            FastAPI service, settings, secrets, Cloud Run Job entrypoint
orchestrator/   Supervisor, planner, routing, state transitions, stores, events
agents/         Discovery, negotiation, creative, decision, protocol envelopes
tests/          Unit tests, storyboards, and sample goals
Dockerfile      Cloud Run service image
Dockerfile.job  Cloud Run Job image
cloudbuild.yaml Example build and deploy pipeline
```
