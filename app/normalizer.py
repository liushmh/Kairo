"""Normalize request body into a routing prompt for the router LLM."""

import json
from typing import Any


def normalize_to_routing_prompt(body: dict[str, Any]) -> str:
    """
    Turn any input + prompt into a single routing prompt string.
    Uses prompt, messages, data, context, domain, prefer_cost.
    """
    parts: list[str] = []

    prompt = body.get("prompt")
    if isinstance(prompt, str) and prompt.strip():
        parts.append(f"Prompt: {prompt.strip()}")

    messages = body.get("messages")
    if isinstance(messages, list) and messages:
        for m in messages:
            role = m.get("role", "unknown")
            content = m.get("content")
            if content is not None:
                text = content if isinstance(content, str) else json.dumps(content)
                parts.append(f"[{role}]: {text[:500]}{'...' if len(text) > 500 else ''}")

    data = body.get("data")
    if data is not None:
        try:
            data_str = json.dumps(data) if not isinstance(data, str) else data
            parts.append(f"Data: {data_str[:1000]}{'...' if len(data_str) > 1000 else ''}")
        except (TypeError, ValueError):
            parts.append("Data: (non-serializable)")

    context = body.get("context")
    if isinstance(context, str) and context.strip():
        parts.append(f"Context: {context.strip()}")
    elif isinstance(context, (list, dict)):
        parts.append(f"Context: {json.dumps(context)[:500]}")

    domain = body.get("domain")
    if domain:
        parts.append(f"Domain hint: {domain}")

    prefer_cost = body.get("prefer_cost")
    if prefer_cost:
        parts.append(f"Prefer cost: {prefer_cost}")

    if not parts:
        return "User request with no prompt, messages, or data provided."

    return "\n".join(parts)


def get_forwarding_payload(body: dict[str, Any]) -> dict[str, Any]:
    """
    Return the payload to send to the selected model (original prompt/messages).
    Suitable for OpenAI chat completions.
    """
    messages = body.get("messages")
    if isinstance(messages, list) and messages:
        return {"messages": messages}

    prompt = body.get("prompt")
    if isinstance(prompt, str):
        return {"messages": [{"role": "user", "content": prompt}]}

    # Fallback: use full body as context and an empty user message, or single user message from data
    data = body.get("data")
    content = str(data) if data is not None else "No prompt or messages provided."
    return {"messages": [{"role": "user", "content": content}]}
