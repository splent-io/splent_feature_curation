"""The review screens and the owner's request, through the web (GV-2): who
opens the queue, what deciding there does, and the request for a withdrawal
from a dataset's page."""

import pytest
from splent_framework.db import db

from splent_io.splent_feature_curation.models import CurationRequest
from splent_io.splent_feature_dataset.models import DataSet


@pytest.fixture
def accounts(test_client, make_user):
    with test_client.application.app_context():
        return {
            "owner": make_user("ada@example.com").id,
            "admin": make_user("curator@example.com", role="admin").id,
            "staff": make_user("staff@example.com", role="staff").id,
        }


@pytest.fixture
def waiting(test_client, accounts, make_draft, provider, mails):
    """A draft of the owner, sent to review: its request's id, and its id."""
    from splent_io.splent_feature_auth.models import User
    from splent_io.splent_feature_dataset.publishing import PublishDataset

    with test_client.application.app_context():
        draft = make_draft(db.session.get(User, accounts["owner"]))
        PublishDataset().request(draft)
        request = CurationRequest.query.filter_by(dataset_id=draft.id).one()
        return request.id, draft.id


@pytest.fixture
def published(test_client, accounts, make_published):
    from splent_io.splent_feature_auth.models import User

    with test_client.application.app_context():
        dataset = make_published(db.session.get(User, accounts["owner"]))
        return dataset.id, dataset.get_uvlhub_doi_path()


def _page(test_client, landing) -> str:
    return test_client.get(landing, follow_redirects=True).data.decode()


def test_only_the_reviewers_open_the_queue(test_client, accounts, login, monkeypatch):
    assert test_client.get("/admin/curation").status_code == 302
    for email, status in (
        ("ada@example.com", 403),
        ("staff@example.com", 403),
        ("curator@example.com", 200),
    ):
        login(email)
        assert test_client.get("/admin/curation").status_code == status, email
        test_client.get("/logout")

    monkeypatch.setitem(
        test_client.application.config, "CURATION_REVIEWER_ROLES", ["staff"]
    )
    login("staff@example.com")
    assert test_client.get("/admin/curation").status_code == 200


def test_the_queue_lists_what_waits(test_client, waiting, login):
    login("curator@example.com")

    body = test_client.get("/admin/curation").data.decode()

    assert "Some models" in body
    assert "ada@example.com" in body
    request_id, _ = waiting
    assert f"/admin/curation/{request_id}" in body


def test_a_curator_approves_from_its_page(test_client, waiting, login, provider):
    request_id, dataset_id = waiting
    login("curator@example.com")
    page = test_client.get(f"/admin/curation/{request_id}")
    assert page.status_code == 200
    assert "Approve" in page.data.decode()

    response = test_client.post(f"/admin/curation/{request_id}/approve", data={})

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/curation")
    with test_client.application.app_context():
        assert db.session.get(DataSet, dataset_id).status == "published"


def test_a_markdown_description_reads_as_its_words(test_client, waiting, login):
    """The request page says what a description says: stripping the tags of
    a Markdown one left its asterisks and hashes in, so it reads dataset's
    description_text (0.13.0) instead."""
    request_id, dataset_id = waiting
    with test_client.application.app_context():
        meta = db.session.get(DataSet, dataset_id).ds_meta_data
        if not hasattr(meta, "description_text"):
            pytest.skip("a dataset older than 0.13.0 keeps no Markdown")
        meta.description = "## Cars\n\nSome **bold** models"
        meta.description_format = "markdown"
        db.session.commit()
    login("curator@example.com")

    body = test_client.get(f"/admin/curation/{request_id}").data.decode()

    assert "Some bold models" in body
    assert "**" not in body and "## Cars" not in body


def test_a_rejection_without_why_is_refused_on_its_page(test_client, waiting, login):
    request_id, dataset_id = waiting
    login("curator@example.com")

    response = test_client.post(
        f"/admin/curation/{request_id}/reject", data={"note": ""}
    )

    assert response.headers["Location"].endswith(f"/admin/curation/{request_id}")
    with test_client.application.app_context():
        assert db.session.get(DataSet, dataset_id).status == "submitted"


def test_nobody_else_decides(test_client, waiting, login):
    request_id, dataset_id = waiting
    login("ada@example.com")

    assert test_client.post(f"/admin/curation/{request_id}/approve").status_code == 403
    with test_client.application.app_context():
        assert db.session.get(DataSet, dataset_id).status == "submitted"


def test_the_owner_asks_for_a_withdrawal_from_its_page(
    test_client, published, login, mails
):
    dataset_id, landing = published
    login("ada@example.com")
    page = test_client.get(landing, follow_redirects=True).data.decode()
    assert "Ask for its withdrawal" in page

    response = test_client.post(
        f"/datasets/{dataset_id}/withdrawal-request",
        data={"reason": "It duplicates another record.", "code": "duplicate"},
    )

    assert response.status_code == 302
    assert response.headers["Location"].rstrip("/").endswith(landing.rstrip("/"))
    with test_client.application.app_context():
        request = CurationRequest.query.filter_by(
            dataset_id=dataset_id, kind="withdrawal"
        ).one()
        assert (request.reason, request.withdrawal_code) == (
            "It duplicates another record.",
            "duplicate",
        )
    assert "Withdrawal asked for" in _page(test_client, landing)

    test_client.post(f"/datasets/{dataset_id}/withdrawal-request/cancel")

    assert "Ask for its withdrawal" in _page(test_client, landing)


def test_nobody_else_asks_or_sees_the_way_to(test_client, published, login):
    dataset_id, landing = published
    login("staff@example.com")

    assert "Ask for its withdrawal" not in _page(test_client, landing)
    response = test_client.post(
        f"/datasets/{dataset_id}/withdrawal-request", data={"reason": "Mine."}
    )

    assert response.status_code == 404


def test_the_menu_counts_what_waits(test_client, waiting):
    """The queue's entry in the Administration section, with the count of
    what waits, for a curator."""
    from flask_login import login_user
    from splent_framework.nav.menu_registry import menu
    from splent_io.splent_feature_auth.models import User

    with test_client.application.test_request_context("/admin/curation"):
        login_user(User.query.filter_by(email="curator@example.com").one())
        entries = {entry["key"]: entry for entry in menu("admin")}

    assert entries["curation"]["badge"] == 1
