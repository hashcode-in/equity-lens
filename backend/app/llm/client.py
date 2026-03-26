"""
Unified LLM client — abstracts OpenAI, Anthropic, and Google Gemini
behind a single interface used by all agents and the embedder.

Chat  → llm_chat(messages, json_mode, use_strong) -> str
Embed → embed_texts_async(texts) -> list[list[float]]
       embed_texts_sync(texts)  -> list[list[float]]   (Celery workers)
"""
import json
import logging
from typing import Optional

from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

# ── Type alias shared across agents ──────────────────────────────────────────
Message = dict  # {"role": "system"|"user"|"assistant", "content": str}


# ─────────────────────────────────────────────────────────────────────────────
# Async chat
# ─────────────────────────────────────────────────────────────────────────────

async def llm_chat(
    messages: list[Message],
    json_mode: bool = False,
    use_strong: bool = False,
    max_tokens: int = 1500,
    temperature: float = 0,
) -> tuple[str, dict]:
    """
    Returns (content_str, token_usage_dict).
    Dispatches to the configured provider.
    """
    provider = settings.llm_provider
    if provider == "openai":
        return await _openai_chat(messages, json_mode, use_strong, max_tokens, temperature)
    elif provider == "anthropic":
        return await _anthropic_chat(messages, json_mode, use_strong, max_tokens, temperature)
    elif provider == "google":
        return await _google_chat(messages, json_mode, use_strong, max_tokens, temperature)
    else:
        raise ValueError(f"Unknown LLM provider: {provider!r}")


# ── OpenAI ────────────────────────────────────────────────────────────────────

async def _openai_chat(messages, json_mode, use_strong, max_tokens, temperature):
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    model = settings.strong_model if use_strong else settings.chat_model

    kwargs = dict(
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    response = await client.chat.completions.create(**kwargs)
    content = response.choices[0].message.content or ""
    usage = {
        "prompt_tokens": response.usage.prompt_tokens,
        "completion_tokens": response.usage.completion_tokens,
        "total_tokens": response.usage.total_tokens,
        "model": model,
    }
    return content, usage


# ── Anthropic ─────────────────────────────────────────────────────────────────

async def _anthropic_chat(messages, json_mode, use_strong, max_tokens, temperature):
    import anthropic
    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
    model = settings.strong_model if use_strong else settings.chat_model

    # Anthropic separates system prompt from user messages
    system_content = ""
    filtered: list[Message] = []
    for m in messages:
        if m["role"] == "system":
            system_content += m["content"] + "\n"
        else:
            filtered.append(m)

    if json_mode:
        system_content += "\nRespond ONLY with valid JSON — no markdown fences, no prose."

    response = await client.messages.create(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        system=system_content.strip() or anthropic.NOT_GIVEN,
        messages=filtered,
    )
    content = response.content[0].text if response.content else ""
    usage = {
        "prompt_tokens": response.usage.input_tokens,
        "completion_tokens": response.usage.output_tokens,
        "total_tokens": response.usage.input_tokens + response.usage.output_tokens,
        "model": model,
    }
    return content, usage


# ── Google Gemini ─────────────────────────────────────────────────────────────

async def _google_chat(messages, json_mode, use_strong, max_tokens, temperature):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=settings.google_api_key)
    model_name = settings.strong_model if use_strong else settings.chat_model

    # Merge system prompt into first user turn (Gemini uses system_instruction separately)
    system_parts = [m["content"] for m in messages if m["role"] == "system"]
    user_turns = [m for m in messages if m["role"] != "system"]

    contents = []
    for m in user_turns:
        role = "user" if m["role"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part(text=m["content"])]))

    config = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_tokens,
        response_mime_type="application/json" if json_mode else "text/plain",
        system_instruction="\n".join(system_parts) if system_parts else None,
    )

    response = await client.aio.models.generate_content(
        model=model_name,
        contents=contents,
        config=config,
    )
    content = response.text or ""
    usage = {
        "prompt_tokens": response.usage_metadata.prompt_token_count or 0,
        "completion_tokens": response.usage_metadata.candidates_token_count or 0,
        "total_tokens": response.usage_metadata.total_token_count or 0,
        "model": model_name,
    }
    return content, usage


# ─────────────────────────────────────────────────────────────────────────────
# Embeddings (async — for FastAPI / agents)
# ─────────────────────────────────────────────────────────────────────────────

async def embed_texts_async(
    texts: list[str],
    batch_size: int = 100,
) -> list[list[float]]:
    provider = settings.embedding_provider
    if provider == "openai":
        return await _openai_embed_async(texts, batch_size)
    elif provider == "google":
        return await _google_embed_async(texts, batch_size)
    else:
        raise ValueError(f"Unsupported embedding provider: {provider!r}")


async def _openai_embed_async(texts, batch_size):
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    results = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        response = await client.embeddings.create(model=settings.embedding_model, input=batch)
        results.extend([e.embedding for e in response.data])
    return results


async def _google_embed_async(texts, batch_size):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=settings.google_api_key)
    results = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        response = await client.aio.models.embed_content(
            model=settings.embedding_model,
            contents=batch,
            config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
        )
        results.extend([e.values for e in response.embeddings])
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Embeddings (sync — for Celery workers, which cannot use asyncio)
# ─────────────────────────────────────────────────────────────────────────────

def embed_texts_sync(
    texts: list[str],
    batch_size: int = 100,
) -> list[Optional[list[float]]]:
    provider = settings.embedding_provider
    if provider == "openai":
        return _openai_embed_sync(texts, batch_size)
    elif provider == "google":
        return _google_embed_sync(texts, batch_size)
    else:
        raise ValueError(f"Unsupported embedding provider: {provider!r}")


def _openai_embed_sync(texts, batch_size):
    from openai import OpenAI
    client = OpenAI(api_key=settings.openai_api_key)
    results = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        response = client.embeddings.create(model=settings.embedding_model, input=batch)
        results.extend([e.embedding for e in response.data])
    return results


def _google_embed_sync(texts, batch_size):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=settings.google_api_key)
    results = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        response = client.models.embed_content(
            model=settings.embedding_model,
            contents=batch,
            config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
        )
        results.extend([e.values for e in response.embeddings])
    return results
