"""Thin local Ollama client. Never touches the network beyond 127.0.0.1:11434; failures degrade, never raise into callers."""
from __future__ import annotations
import json, time
import httpx
from . import config


_cache: dict = {"t": 0.0, "v": None}


async def available(timeout: float = 4.0) -> dict:
    """Ollama status, cached for 8 s (a busy/loading Ollama can be slow to answer /api/tags; a transient miss must not flip the UI to 'offline')."""
    now = time.monotonic()
    if _cache["v"] is not None and now - _cache["t"] < 8:
        return _cache["v"]
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.get(f"{config.OLLAMA_URL}/api/tags")
            names = [m["name"] for m in r.json().get("models", [])]
            v = {"up": True, "models": names, "model": config.OLLAMA_MODEL, "model_present": config.OLLAMA_MODEL in names}
    except Exception as e:
        if _cache["v"] is not None and _cache["v"].get("up") and now - _cache["t"] < 60:
            return _cache["v"]                      # keep the last good answer for a minute through a transient stall
        v = {"up": False, "error": type(e).__name__, "model": config.OLLAMA_MODEL, "model_present": False, "models": []}
    _cache.update(t=now, v=v)
    return v


async def chat(messages: list[dict], *, schema: dict | None = None, temperature: float = 0.0, num_predict: int = 700, images: list[str] | None = None, model: str | None = None) -> dict:
    """Returns {ok, content, ms, model, error}. `schema` requests Ollama structured output (JSON-schema-constrained decoding)."""
    body = {"model": model or config.OLLAMA_MODEL, "stream": False, "think": False, "messages": messages, "options": {"temperature": temperature, "num_predict": num_predict, "seed": 7}, "keep_alive": "20m"}
    if schema: body["format"] = schema
    if images: body["messages"][-1]["images"] = images
    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=config.OLLAMA_TIMEOUT_S) as c:
            r = await c.post(f"{config.OLLAMA_URL}/api/chat", json=body)
            r.raise_for_status(); d = r.json()
        return {"ok": True, "content": d["message"]["content"], "ms": int((time.perf_counter() - t0) * 1000), "model": body["model"], "eval_count": d.get("eval_count")}
    except Exception as e:
        return {"ok": False, "content": "", "ms": int((time.perf_counter() - t0) * 1000), "model": body["model"], "error": f"{type(e).__name__}: {str(e)[:120]}"}
