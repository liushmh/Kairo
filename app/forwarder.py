"""Forward request to the selected model via OpenAI-compatible API."""

from typing import Any

from openai import OpenAI

from app.catalog import get_model_info
from app.config import get_settings


def forward_to_model(
    catalog_model_id: str,
    messages: list[dict[str, Any]],
    **kwargs: Any,
) -> Any:
    """
    Call the OpenAI-compatible API with the selected model and given messages.
    Uses the model's endpoint if set, otherwise OPENAI_BASE_URL.
    """
    info = get_model_info(catalog_model_id)
    if not info:
        raise ValueError(f"Unknown catalog model id: {catalog_model_id}")

    settings = get_settings()
    base_url = info.get("endpoint") or settings.openai_base_url
    client = OpenAI(api_key=settings.openai_api_key, base_url=base_url)

    payload: dict[str, Any] = {
        "model": info["api_model_id"],
        "messages": messages,
        **kwargs,
    }
    response = client.chat.completions.create(**payload)
    return response
