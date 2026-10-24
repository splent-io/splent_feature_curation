import os

import pytest

from splent_framework.fixtures.fixtures import *  # noqa: F401,F403

PASSWORD = "secret-123456"


@pytest.fixture(autouse=True)
def a_curated_hub(tmp_path, monkeypatch, test_app):
    """Every test runs on a hub whose policy is curated, that trusts the
    accounts with a published dataset and whose administrators review,
    keeps its files under tmp_path and takes a file of any kind (hubfile's
    generic type), whatever the product says."""
    monkeypatch.setenv("PROTECTED_UPLOADS_DIR", str(tmp_path / "protected"))
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    config = test_app.config
    for key, value in {
        "HUBFILE_STORAGE_ROOT": str(tmp_path / "hubfile"),
        "HUBFILE_FILE_EXTENSIONS": ["*"],
        "APIKEYS_SCOPES": [],
        "APIKEYS_HEADER_ALIASES": [],
        "DATASET_PUBLISH_POLICY": "curated",
        "DATASET_PUBLISH_PAUSED": False,
        "CURATION_TRUSTED_ACCOUNTS": "published",
        "CURATION_REVIEWER_ROLES": ["admin"],
        "CURATION_NOTIFY_REVIEWERS": True,
    }.items():
        monkeypatch.setitem(config, key, value)


# ── A provider and a mail of the tests' own ──────────────────────────────────


@pytest.fixture
def provider(test_app, monkeypatch):
    """A publication provider whose records live in memory
    (providers.FakeProvider), registered as "fake" and made the default; the
    app's are put back when the test ends."""
    from splent_io.splent_feature_curation.tests.providers import FakeProvider
    from splent_io.splent_feature_dataset.publication import (
        EXTENSION,
        register_deposition_provider,
    )

    monkeypatch.setitem(
        test_app.extensions, EXTENSION, dict(test_app.extensions.get(EXTENSION, {}))
    )
    monkeypatch.setattr(
        test_app, "splent_services", dict(getattr(test_app, "splent_services", {}))
    )
    register_deposition_provider(test_app, FakeProvider)
    monkeypatch.setitem(test_app.config, "DATASET_PUBLICATION_PROVIDER", "fake")
    FakeProvider.reset()
    return FakeProvider


@pytest.fixture
def mails(test_app, monkeypatch):
    """The mails sent, as (to, subject, body), through the tests' own
    MailService (providers.FakeMail), whether or not the app has mail."""
    from splent_framework.services.service_locator import register_service
    from splent_io.splent_feature_curation.tests.providers import FakeMail

    monkeypatch.setattr(
        test_app, "splent_services", dict(getattr(test_app, "splent_services", {}))
    )
    FakeMail.sent = []
    register_service(test_app, "MailService", FakeMail)
    return FakeMail.sent


# ── Accounts and datasets ────────────────────────────────────────────────────


@pytest.fixture
def make_user():
    """An account (call inside an app context): confirmed unless said, of
    ``role``, carried over from an older site when ``origin`` says so."""
    from splent_framework.db import db
    from splent_io.splent_feature_auth.repositories import UserRepository

    def _make(email="ada@example.com", role="user", confirmed=True, origin=None):
        kwargs = {"email": email, "password": PASSWORD, "role": role}
        if origin:
            kwargs["account_origin"] = origin
        user = UserRepository().create(**kwargs)
        if not confirmed:
            user.email_verified_at = None
            db.session.commit()
        return user

    return _make


@pytest.fixture
def make_draft(tmp_path):
    """A draft with one file, ready to publish (call inside an app context)."""
    from splent_framework.db import db
    from splent_io.splent_feature_dataset.models import Author, DataSet, DSMetaData
    from splent_io.splent_feature_hubfile.services import HubfileService

    def _make(user, title="Some models"):
        meta = DSMetaData(title=title, description="What they are", tags="curation")
        db.session.add(meta)
        db.session.flush()
        db.session.add(
            Author(name="Lovelace, Ada", affiliation="Engine", ds_meta_data_id=meta.id)
        )
        dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id)
        db.session.add(dataset)
        db.session.commit()
        source = tmp_path / "sources" / f"{dataset.id}.uvl"
        os.makedirs(source.parent, exist_ok=True)
        source.write_text("features\n    Root\n")
        HubfileService().store_file(dataset.id, str(source), name="model.uvl")
        db.session.commit()
        return dataset

    return _make


@pytest.fixture
def make_published():
    """A published dataset of ``user`` (call inside an app context): a DOI
    is what makes a row inserted without its state published."""
    from splent_framework.db import db
    from splent_io.splent_feature_dataset.models import DataSet, DSMetaData

    def _make(user, title="Published models", number=1):
        meta = DSMetaData(
            title=title,
            description="d",
            dataset_doi=f"10.5072/published.{user.id}.{number}",
            deposition_id=None,
        )
        db.session.add(meta)
        db.session.flush()
        dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id, provider="fake")
        db.session.add(dataset)
        db.session.commit()
        return dataset

    return _make


@pytest.fixture
def login(test_client):
    def _login(email="ada@example.com"):
        test_client.post("/login", data={"email": email, "password": PASSWORD})

    return _login
