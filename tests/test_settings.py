import importlib

import pytest

import settings

ENV_NAMES = [
    "GEMINI_API_KEY",
    "FACEBOOK_PAGE_ID",
    "FACEBOOK_ACCESS_TOKEN",
    "INSTAGRAM_BUSINESS_ID",
    "INSTAGRAM_ACCESS_TOKEN",
]


@pytest.fixture
def reload_settings(monkeypatch):
    def _reload(env):
        for name in ENV_NAMES:
            monkeypatch.delenv(name, raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        return importlib.reload(settings)

    yield _reload
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    importlib.reload(settings)


def test_settings_default_to_empty_without_env(reload_settings):
    module = reload_settings({})
    assert module.GEMINI_API_KEY == ""
    assert module.FACEBOOK_PAGE_ID == ""
    assert module.FACEBOOK_ACCESS_TOKEN == ""
    assert module.INSTAGRAM_BUSINESS_ID == ""
    assert module.INSTAGRAM_ACCESS_TOKEN == ""


def test_settings_read_environment_variables(reload_settings):
    module = reload_settings(
        {
            "GEMINI_API_KEY": "test-gemini-key",
            "FACEBOOK_PAGE_ID": "12345",
            "FACEBOOK_ACCESS_TOKEN": "test-fb-token",
            "INSTAGRAM_BUSINESS_ID": "67890",
            "INSTAGRAM_ACCESS_TOKEN": "test-ig-token",
        }
    )
    assert module.GEMINI_API_KEY == "test-gemini-key"
    assert module.FACEBOOK_PAGE_ID == "12345"
    assert module.FACEBOOK_ACCESS_TOKEN == "test-fb-token"
    assert module.INSTAGRAM_BUSINESS_ID == "67890"
    assert module.INSTAGRAM_ACCESS_TOKEN == "test-ig-token"


def test_settings_strip_whitespace(reload_settings):
    module = reload_settings({"GEMINI_API_KEY": "  padded-key  "})
    assert module.GEMINI_API_KEY == "padded-key"
