"""curation's parameters, as product:validate and the framework read them:
who is trusted (D4), who reviews, and whether the reviewers are mailed."""

import os
import tomllib
from pathlib import Path

import pytest
from splent_framework.params.schema import ParamError, parse_schema

from splent_io import splent_feature_curation
from splent_io.splent_feature_curation import config
from splent_io.splent_feature_curation.services import (
    TRUST_CARRIED_OVER,
    TRUST_NONE,
    TRUST_PUBLISHED,
)

PYPROJECT = (
    Path(splent_feature_curation.__file__).resolve().parents[3] / "pyproject.toml"
)

#: Where the product lives, before the tests point WORKING_DIR at their own
#: folder (conftest.py).
WORKING_DIR = os.environ.get("WORKING_DIR", "")


@pytest.fixture(scope="module")
def declared():
    splent = tomllib.loads(PYPROJECT.read_text())["tool"]["splent"]
    assert set(splent["config"]) == set(splent["config_schema"])
    return parse_schema(
        "splent_feature_curation", splent["config_schema"], splent["config"]
    )


def test_every_key_has_a_schema_that_reads(declared):
    assert declared.errors == []
    assert set(declared.params) == {
        "CURATION_TRUSTED_ACCOUNTS",
        "CURATION_REVIEWER_ROLES",
        "CURATION_NOTIFY_REVIEWERS",
    }
    for param in declared.params.values():
        param.convert(param.default)


def test_the_trust_rules_are_the_services(declared):
    trusted = declared.get("CURATION_TRUSTED_ACCOUNTS")

    assert set(trusted.choices) == {TRUST_NONE, TRUST_PUBLISHED, TRUST_CARRIED_OVER}
    assert trusted.default == TRUST_PUBLISHED == config.DEFAULT_TRUSTED_ACCOUNTS


@pytest.mark.parametrize(
    "key, value",
    [
        ("CURATION_TRUSTED_ACCOUNTS", "everyone"),
        ("CURATION_REVIEWER_ROLES", "user"),
        ("CURATION_NOTIFY_REVIEWERS", "sometimes"),
    ],
)
def test_a_value_the_schema_refuses(declared, key, value):
    with pytest.raises(ParamError):
        declared.get(key).convert(value)


def test_config_reads_the_same_defaults(monkeypatch):
    for key in ("CURATION_TRUSTED_ACCOUNTS", "CURATION_REVIEWER_ROLES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CURATION_NOTIFY_REVIEWERS", "false")

    class App:
        config = {}

    config.inject_config(App)

    assert App.config == {
        "CURATION_TRUSTED_ACCOUNTS": "published",
        "CURATION_REVIEWER_ROLES": ["admin"],
        "CURATION_NOTIFY_REVIEWERS": False,
    }


def test_a_hub_with_curation_starts_curated(test_app, monkeypatch):
    """dataset refuses a curated product without a reviewer at boot, reading
    what the product declares; this one installs curation."""
    from splent_io.splent_feature_dataset.policy import check_at_boot

    monkeypatch.setenv("WORKING_DIR", WORKING_DIR)

    class App:
        config = {"DATASET_PUBLISH_POLICY": "curated"}

    with test_app.app_context():
        check_at_boot(App)
