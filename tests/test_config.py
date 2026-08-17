import importlib.util
import pathlib

import pytest


CONFIG_PATH = (
    pathlib.Path(__file__).parents[1]
    / "ckan-python-scripts" / "common" / "config.py"
)
SPEC = importlib.util.spec_from_file_location("script_config", str(CONFIG_PATH))
CONFIG = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CONFIG)


def test_missing_configuration_names_variables_without_values(monkeypatch):
    monkeypatch.delenv("CKAN_URL", raising=False)
    monkeypatch.setenv("CKAN_API_TOKEN", "sensitive-token-value")

    with pytest.raises(CONFIG.MissingEnvironmentError) as error:
        CONFIG.ckan_api_config()

    assert "CKAN_URL" in str(error.value)
    assert "sensitive-token-value" not in str(error.value)


def test_harvester_configuration_requires_source_id(monkeypatch):
    monkeypatch.setenv("CKAN_URL", "https://example.invalid")
    monkeypatch.setenv("CKAN_API_TOKEN", "sensitive-token-value")
    monkeypatch.delenv("CKAN_SOURCE_ID", raising=False)

    with pytest.raises(CONFIG.MissingEnvironmentError) as error:
        CONFIG.ckan_api_config(require_source_id=True)

    assert "CKAN_SOURCE_ID" in str(error.value)
    assert "sensitive-token-value" not in str(error.value)
