"""FastAPI app: single POST route that normalizes -> router LLM -> forward -> response; CRUD for models."""

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.catalog import get_default_model_id
from app import db
from app.forwarder import forward_to_model
from app.normalizer import get_forwarding_payload, normalize_to_routing_prompt
from app.router_llm import select_model

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="LLM Router",
    description="Route requests to the best model by cost, size, and domain; manage models via CRUD.",
    lifespan=lifespan,
)


class ChatMessage(BaseModel):
    role: str
    content: str | list[Any] = ""


class ModelCreate(BaseModel):
    id: str
    api_model_id: str
    cost: str = ""
    size: str = ""
    domain: str = ""
    description: str = ""
    endpoint: str | None = None
    is_default: bool = False


class ModelUpdate(BaseModel):
    api_model_id: str | None = None
    cost: str | None = None
    size: str | None = None
    domain: str | None = None
    description: str | None = None
    endpoint: str | None = None
    is_default: bool | None = None


class ChatRequest(BaseModel):
    prompt: str | None = None
    messages: list[ChatMessage] | None = None
    data: dict[str, Any] | None = None
    context: str | dict[str, Any] | list[Any] | None = None
    domain: str | None = None
    prefer_cost: str | None = None


def _body_to_dict(body: ChatRequest) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if body.prompt is not None:
        out["prompt"] = body.prompt
    if body.messages is not None:
        out["messages"] = [m.model_dump() for m in body.messages]
    if body.data is not None:
        out["data"] = body.data
    if body.context is not None:
        out["context"] = body.context
    if body.domain is not None:
        out["domain"] = body.domain
    if body.prefer_cost is not None:
        out["prefer_cost"] = body.prefer_cost
    return out


# ----- Model CRUD -----


@app.get("/v1/models")
async def list_models():
    """List all registered models (cost, size, domain, endpoint, etc.)."""
    return db.list_models()


@app.get("/v1/models/{model_id}")
async def get_model(model_id: str):
    """Get one model by catalog id."""
    m = db.get_model(model_id)
    if not m:
        raise HTTPException(status_code=404, detail="Model not found.")
    return m


@app.post("/v1/models")
async def add_model(body: ModelCreate):
    """Add a new model. Use endpoint to call a different API for this model."""
    existing = db.get_model(body.id)
    if existing:
        raise HTTPException(status_code=409, detail="Model id already exists.")
    return db.add_model(
        id=body.id,
        api_model_id=body.api_model_id,
        cost=body.cost,
        size=body.size,
        domain=body.domain,
        description=body.description,
        endpoint=body.endpoint,
        is_default=body.is_default,
    )


@app.patch("/v1/models/{model_id}")
async def update_model(model_id: str, body: ModelUpdate):
    """Update a model (partial)."""
    m = db.update_model(
        model_id,
        api_model_id=body.api_model_id,
        cost=body.cost,
        size=body.size,
        domain=body.domain,
        description=body.description,
        endpoint=body.endpoint,
        is_default=body.is_default,
    )
    if not m:
        raise HTTPException(status_code=404, detail="Model not found.")
    return m


@app.delete("/v1/models/{model_id}")
async def remove_model(model_id: str):
    """Remove a model by catalog id."""
    if not db.remove_model(model_id):
        raise HTTPException(status_code=404, detail="Model not found.")
    return {"ok": True, "id": model_id}


@app.post("/v1/chat")
async def chat(body: ChatRequest) -> JSONResponse:
    """
    Accept prompt/messages/data, choose a model via router LLM, then forward to that model.
    Response mirrors OpenAI chat completions; X-Routed-Model header indicates chosen catalog id.
    """
    req_dict = _body_to_dict(body)
    routing_prompt = normalize_to_routing_prompt(req_dict)
    payload = get_forwarding_payload(req_dict)
    messages = payload.get("messages", [])

    if not messages:
        raise HTTPException(status_code=400, detail="No prompt or messages provided.")

    try:
        model_id = select_model(routing_prompt)
    except Exception as e:
        logger.warning("Router LLM failed, using default model: %s", e)
        model_id = get_default_model_id() or "small-general"

    try:
        response = forward_to_model(model_id, messages)
    except Exception as e:
        logger.warning("Forward to %s failed: %s", model_id, e)
        fallback_id = get_default_model_id()
        if fallback_id and fallback_id != model_id:
            try:
                response = forward_to_model(fallback_id, messages)
                model_id = fallback_id
            except Exception as e2:
                logger.error("Fallback forward failed: %s", e2)
                raise HTTPException(status_code=502, detail="Model request failed and fallback failed.") from e2
        else:
            raise HTTPException(status_code=502, detail="Model request failed.") from e

    # Convert OpenAI response to JSON-serializable dict
    out = _completion_to_dict(response)
    return JSONResponse(
        content=out,
        headers={"X-Routed-Model": model_id},
    )


def _completion_to_dict(resp: Any) -> dict[str, Any]:
    """Turn openai completion object into a dict for JSONResponse."""
    return {
        "id": getattr(resp, "id", None),
        "object": getattr(resp, "object", "chat.completion"),
        "created": getattr(resp, "created", None),
        "model": getattr(resp, "model", None),
        "choices": [
            {
                "index": c.index,
                "message": {
                    "role": getattr(c.message, "role", "assistant"),
                    "content": getattr(c.message, "content", None),
                },
                "finish_reason": getattr(c, "finish_reason", None),
            }
            for c in (resp.choices or [])
        ],
        "usage": (
            {
                "prompt_tokens": resp.usage.prompt_tokens,
                "completion_tokens": resp.usage.completion_tokens,
                "total_tokens": resp.usage.total_tokens,
            }
            if getattr(resp, "usage", None)
            else None
        ),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
