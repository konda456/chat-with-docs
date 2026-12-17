"""Chat model providers behind one tiny interface: complete(system, messages) -> str."""
from __future__ import annotations

import re
from functools import lru_cache

from config.env import CONFIG, GROQ_BASE_URL


class LLMError(Exception):
    pass


class LLM:
    def complete(self, system: str, messages: list[dict]) -> str:
        raise NotImplementedError


class GroqLLM(LLM):
    """Groq speaks the OpenAI chat API, so we use the openai client pointed at Groq."""

    def __init__(self, model: str, api_key: str):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, base_url=GROQ_BASE_URL, max_retries=2, timeout=90)
        self.model = model

    def complete(self, system, messages):
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                temperature=0,
                max_tokens=1500,
                messages=[{"role": "system", "content": system}, *messages],
            )
        except Exception as e:  # noqa: BLE001
            raise LLMError(f"Groq request failed: {e}") from e
        return resp.choices[0].message.content or ""


class FakeLLM(LLM):
    """Deterministic, offline. Quotes the first line of source [1] that shares a word with the question."""

    def complete(self, system, messages):
        prompt = messages[-1]["content"]
        q = prompt.split("QUESTION:", 1)[-1].lower()
        words = {w for w in re.findall(r"[a-z0-9]+", q) if len(w) > 2}
        m = re.search(r"<source id=\"1\"[^\n]*>\n(.*?)</source>", prompt, re.S)
        if not m:
            return "NOT_FOUND"
        lines = [ln for ln in m.group(1).splitlines() if ln.strip()]
        for ln in lines:
            if words & set(re.findall(r"[a-z0-9]+", ln.lower())):
                return f"{ln.strip()} [1]"
        return "NOT_FOUND"


@lru_cache(maxsize=1)
def get_llm() -> LLM:
    if CONFIG.llm_provider == "groq":
        return GroqLLM(CONFIG.llm_model, CONFIG.groq_api_key)
    return FakeLLM()
