from dataclasses import replace

from config.env import CONFIG, problems


def test_missing_keys_are_reported():
    base = replace(CONFIG, secret_key="x", llm_provider="anthropic", anthropic_api_key="", embedding_provider="local")
    errs = problems(base)
    assert any("ANTHROPIC_API_KEY" in e for e in errs)
    assert problems(replace(base, anthropic_api_key="k")) == []
    assert any("DJANGO_SECRET_KEY" in e for e in problems(replace(base, secret_key="", anthropic_api_key="k")))
    assert any("OPENAI_API_KEY" in e for e in problems(replace(base, anthropic_api_key="k", embedding_provider="openai")))
