## Kairo LLM Router

Kairo is a small FastAPI service that routes each incoming request to the most appropriate LLM model based on the **full user input** (prompt, messages, extra data, domain, cost preferences, etc.).

Instead of always calling a single model, the router:

- Normalizes arbitrary input into a **routing prompt**.
- Asks a **router LLM** to pick the best model from a catalog (cost, size, domain, endpoint).
- Forwards the request to the selected model via an **OpenAI‑compatible API**.

---

## Architecture

- **Normalizer** (`app/normalizer.py`): turns `{prompt, messages, data, context, domain, prefer_cost}` into:
  - a single `routing_prompt` (string for the router LLM),
  - a `forward_payload` (OpenAI‑style `messages`) for the target model.
- **Catalog + DB**:
  - Seed models in `config/models.yaml` (cost, size, domain, `api_model_id`, optional `endpoint`, `default`).
  - SQLite catalog in `data/models.db`, managed by `app/db.py`.
  - `app/catalog.py` exposes helpers for the router and forwarder.
- **Router LLM** (`app/router_llm.py`): uses a small model (e.g. `ROUTER_MODEL=gpt-4o-mini`) to pick a **catalog id**.
- **Forwarder** (`app/forwarder.py`): calls the chosen model via OpenAI‑compatible API:
  - Uses model’s `endpoint` if set, otherwise `OPENAI_BASE_URL`.
- **API** (`app/main.py`):
  - `/v1/chat` – main chat endpoint (route + forward).
  - `/v1/routing-prompt` – inspect the generated routing prompt and normalized payload.
  - `/v1/models` CRUD – manage the model catalog at runtime.

---

## Setup

### 1. Install dependencies

```bash
python -m venv .venv
source .venv/bin/activate  # on macOS / Linux
# .venv\Scripts\activate    # on Windows
pip install -r requirements.txt
```

### 2. Configure environment

Copy `.env.example` to `.env` and fill in values:

```bash
cp .env.example .env
```

` .env` fields:

- `OPENAI_BASE_URL` – base URL for OpenAI‑compatible API (default: `https://api.openai.com/v1`).
- `OPENAI_API_KEY` – API key for the OpenAI‑compatible endpoint.
- `ROUTER_MODEL` – model id used by the router LLM (e.g. `gpt-4o-mini`).
- `DB_PATH` (optional) – SQLite path for catalog (default: `data/models.db`).

### 3. Seed catalog

On first start, the app:

- Creates `data/models.db`.
- Seeds from `config/models.yaml` (you can add or comment out models there).

---

## Running the server

From the project root:

```bash
uvicorn app.main:app --reload
```

Server runs by default on `http://localhost:8000`.

You can open the automatic docs:

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

---

## API Overview

### 1. Route and serve: `POST /v1/chat`

Main endpoint that:

1. Normalizes your input into a routing prompt.
2. Uses the router LLM to pick a model from the catalog.
3. Calls the chosen model and returns its OpenAI‑style response.

**Request body** (`ChatRequest`):

```json
{
  "prompt": "Explain this code",
  "messages": [
    { "role": "user", "content": "Explain this code sample..." }
  ],
  "data": { "language": "python" },
  "context": "Short description of the application",
  "domain": "code",
  "prefer_cost": "low"
}
```

- You can send either `prompt` or `messages` (or both).
- `data`, `context`, `domain`, `prefer_cost` are optional hints that influence routing.

**Response**: mirrors OpenAI Chat Completions (`id`, `choices`, `usage`, etc.)  
Headers include:

- `X-Routed-Model`: the catalog id that served this request (e.g. `small-general`, `large-code`).

---

### 2. Inspect routing: `POST /v1/routing-prompt`

This is a helper for debugging and tuning routing.

**Request body**: same as `/v1/chat` (`ChatRequest`).

**Response**:

```json
{
  "routing_prompt": "Prompt: Explain this code...\n[...derived from data/context...]",
  "forward_payload": {
    "messages": [
      { "role": "user", "content": "Explain this code sample..." }
    ]
  }
}
```

Use this endpoint to see exactly what the router LLM sees and what will be forwarded to the final model.

---

### 3. Manage models: `/v1/models` CRUD

Backed by SQLite (`data/models.db`) with seeding from `config/models.yaml`.

#### List models

```bash
GET /v1/models
```

Returns all models:

```json
[
  {
    "id": "small-general",
    "api_model_id": "gpt-4o-mini",
    "cost": "low",
    "size": "small",
    "domain": "general",
    "description": "Fast, cheap, good for simple Q&A and short tasks.",
    "endpoint": null,
    "default": true,
    "created_at": "..."
  },
  ...
]
```

#### Get one model

```bash
GET /v1/models/{id}
```

#### Add a model

```bash
POST /v1/models
Content-Type: application/json

{
  "id": "local-ollama",
  "api_model_id": "llama3",
  "cost": "low",
  "size": "medium",
  "domain": "general",
  "description": "Local Ollama model.",
  "endpoint": "http://localhost:11434/v1",
  "is_default": false
}
```

Notes:

- `endpoint` (optional) overrides `OPENAI_BASE_URL` for that model.
- `is_default: true` makes this model the default (clears previous defaults).

#### Update a model

```bash
PATCH /v1/models/{id}
Content-Type: application/json

{
  "description": "New description",
  "is_default": true
}
```

#### Remove a model

```bash
DELETE /v1/models/{id}
```

---

## How routing works (high‑level)

1. **Input**: user sends `ChatRequest` to `/v1/chat`.
2. **Normalization**: `normalize_to_routing_prompt` builds a text summary from:
   - `prompt`, `messages`, `data`, `context`, `domain`, `prefer_cost`.
3. **Routing call**: `select_model` in `app/router_llm.py`:
   - Builds a system message that instructs the router LLM to pick exactly one model id.
   - Includes a textual summary of the current catalog (id, cost, size, domain, description).
   - Calls the router model (e.g. `gpt-4o-mini`) and parses the returned id.
4. **Forwarding**: `forward_to_model` in `app/forwarder.py`:
   - Looks up the model’s `api_model_id` and `endpoint`.
   - Calls `chat.completions.create` on the appropriate OpenAI‑compatible endpoint.
5. **Response**: `/v1/chat` wraps the response into JSON and sets `X-Routed-Model`.

---

## Development notes

- Code lives under `app/`:
  - `main.py` – FastAPI app and all HTTP routes.
  - `normalizer.py` – routing prompt and payload generation.
  - `router_llm.py` – model selection logic via router LLM.
  - `forwarder.py` – calls selected model.
  - `db.py` – SQLite catalog and CRUD.
  - `catalog.py` – thin layer over DB for router/forwarder.
- `config/models.yaml` is used **only for initial seed**; after that, runtime changes go via `/v1/models`.
- `.gitignore` excludes `.venv`, `.env`, `data/`, `*.db`, `__pycache__/`, etc.

This should be enough to run, inspect, and extend the LLM router for your own use cases.

