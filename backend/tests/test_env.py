from dataclasses import replace

from config.env import CONFIG, problems


def test_missing_keys_are_reported():
    base = replace(CONFIG, secret_key="x", llm_provider="groq", groq_api_key="", embedding_provider="local")
    assert any("GROQ_API_KEY" in e for e in problems(base))
    assert problems(replace(base, groq_api_key="k")) == []
    assert any("DJANGO_SECRET_KEY" in e for e in problems(replace(base, secret_key="", groq_api_key="k")))
