"""Router LLM: one OpenAI-compatible call to select which model id should serve the request."""

import re

from openai import OpenAI

from app.catalog import get_catalog_for_router, get_default_model_id, is_valid_catalog_id
from app.config import get_settings


def select_model(routing_prompt: str, catalog_description: str | None = None) -> str:
    """
    Use the router LLM to choose one catalog model id for this request.
    Returns catalog id. Falls back to default model if response is invalid.
    """
    settings = get_settings()
    catalog = catalog_description or get_catalog_for_router()
    client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)

    system = """You are a router. Given the model catalog and the user request description below, choose exactly one model from the catalog that best fits the request (consider cost, size, and domain). Respond with exactly one line containing only the model id, e.g. small-general or large-code. No explanation, no quotes, no punctuation after the id."""

    user = f"""Model catalog:\n{catalog}\n\nUser request description:\n{routing_prompt}"""

    try:
        response = client.chat.completions.create(
            model=settings.router_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=50,
        )
        raw = (response.choices[0].message.content or "").strip()
        model_id = _parse_model_id(raw)
        if model_id and is_valid_catalog_id(model_id):
            return model_id
    except Exception:
        pass
    return get_default_model_id() or "small-general"


def _parse_model_id(raw: str) -> str | None:
    """Extract a single catalog id from router LLM response."""
    raw = raw.strip().strip('"\'')
    # Take first line and then first token that looks like an id (lowercase, hyphens)
    first_line = raw.split("\n")[0].strip()
    match = re.match(r"^([a-z0-9][a-z0-9-]*)$", first_line)
    if match:
        return match.group(1)
    # Allow "id: small-general" style
    for part in first_line.replace(",", " ").split():
        if re.match(r"^[a-z0-9][a-z0-9-]*$", part):
            return part
    return None
