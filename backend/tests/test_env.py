from dataclasses import replace

from config.env import CONFIG, problems


def test_missing_keys_are_reported():
    base = replace(CONFIG, secret_key="x", llm_provider="groq", groq_api_key="", embedding_provider="local")
    assert any("GROQ_API_KEY" in e for e in problems(base))
    assert problems(replace(base, groq_api_key="k")) == []
    assert any("DJANGO_SECRET_KEY" in e for e in problems(replace(base, secret_key="", groq_api_key="k")))


def test_production_needs_app_url():
    prod = replace(CONFIG, secret_key="x", groq_api_key="k", debug=False, app_url="")
    assert any("APP_URL" in e for e in problems(prod))
    assert problems(replace(prod, app_url="http://13.1.2.3")) == []
    assert any("http://" in e for e in problems(replace(prod, app_url="13.1.2.3")))
