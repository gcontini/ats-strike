"""models.toml and its ATS_<PIPELINE>_<ROLE>_<FIELD> overrides."""

import pytest
from pydantic import ValidationError

from common.models import load_model_config
from pipeline_v2 import ROLES

TOML = """
[provider]
api_key_env = "PROVIDER_KEY"
base_url_env = "PROVIDER_URL"
base_url = "https://provider.example/v1"

[defaults]
max_output_tokens = 8000

[models.v2_compile]
model = "compile-1"
[models.v2_review]
model = "review-1"
use_alternate_provider = 2
[models.v2_allocate]
model = "allocate-1"
[models.v2_varnish]
model = "varnish-1"
structured_output = "json_schema"
extra_body = { thinking_budget = 6000 }
[models.v2_headline]
model = "headline-1"
temperature = 0.1
[models.v2_highlight]
model = "highlight-1"
"""


@pytest.fixture
def load(tmp_path):
    def load(toml=TOML):
        (tmp_path / "models.toml").write_text(toml)
        return load_model_config(tmp_path / "models.toml", "v2", ROLES)

    return load


def test_parses_every_role_with_its_defaults(load):
    config = load()
    assert tuple(config.models) == ROLES
    first = config.models["compile"]
    assert (first.model_provider, first.api, first.structured_output, first.thinking) == (
        "standard",
        "chat_completions",
        "json_mode",
        "auto",
    )
    assert config.models["varnish"].extra_body == {"thinking_budget": 6000}
    assert config.defaults["max_output_tokens"] == 8000


def test_env_overrides_any_key_with_its_type(load, monkeypatch):
    monkeypatch.setenv("ATS_V2_VARNISH_TEMPERATURE", "0.7")
    monkeypatch.setenv("ATS_V2_VARNISH_API", "responses")
    monkeypatch.setenv("ATS_V2_VARNISH_USE_ALTERNATE_PROVIDER", "3")
    monkeypatch.setenv("ATS_V2_VARNISH_EXTRA_BODY", '{"enable_search": true}')
    varnish = load().models["varnish"]
    assert (varnish.temperature, varnish.api, varnish.use_alternate_provider) == (0.7, "responses", 3)
    assert varnish.extra_body == {"enable_search": True}


def test_an_empty_env_value_drops_the_key(load, monkeypatch):
    monkeypatch.setenv("ATS_V2_HEADLINE_TEMPERATURE", "")
    assert load().models["headline"].temperature is None


def test_a_key_nothing_reads_is_rejected(load):
    with pytest.raises(ValidationError, match="web_search"):
        load(TOML.replace('model = "headline-1"', 'model = "headline-1"\nweb_search = true'))


def test_provider_one_prefers_the_env_url_over_the_literal(load, monkeypatch):
    monkeypatch.setenv("PROVIDER_KEY", "k")
    config = load()
    assert config.endpoint(config.models["compile"]) == ("k", "https://provider.example/v1")
    monkeypatch.setenv("PROVIDER_URL", "https://env.example/v1")
    assert config.endpoint(config.models["compile"]) == ("k", "https://env.example/v1")


def test_provider_n_reads_suffixed_vars_and_never_the_literal(load, monkeypatch):
    monkeypatch.setenv("PROVIDER_KEY2", "k2")
    config = load()
    with pytest.raises(RuntimeError, match="PROVIDER_URL2"):
        config.endpoint(config.models["review"])
    monkeypatch.setenv("PROVIDER_URL2", "https://two.example/v1")
    assert config.endpoint(config.models["review"]) == ("k2", "https://two.example/v1")


def test_a_missing_key_is_named(load, monkeypatch):
    monkeypatch.delenv("PROVIDER_KEY", raising=False)
    config = load()
    with pytest.raises(RuntimeError, match="PROVIDER_KEY"):
        config.endpoint(config.models["compile"])
