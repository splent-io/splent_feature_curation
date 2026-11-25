"""Who publishes without review on a curated hub (D4,
CURATION_TRUSTED_ACCOUNTS), and the reviewer dataset asks."""

import pytest
from splent_framework.db import db

from splent_io.splent_feature_curation.reviewer import CurationReviewer
from splent_io.splent_feature_curation.services import CurationService
from splent_io.splent_feature_dataset.policy import publication_reviewer


@pytest.fixture
def trusting(test_client, monkeypatch):
    def _rule(rule):
        monkeypatch.setitem(
            test_client.application.config, "CURATION_TRUSTED_ACCOUNTS", rule
        )

    return _rule


def test_curation_is_the_reviewer_dataset_asks(test_client):
    with test_client.application.app_context():
        assert isinstance(publication_reviewer(), CurationReviewer)


def test_a_new_account_is_not_trusted_and_one_with_a_published_dataset_is(
    test_client, make_user, make_published, trusting
):
    trusting("published")
    with test_client.application.app_context():
        new = make_user()
        assert CurationService().is_trusted(new) is False

        make_published(new)

        assert CurationService().is_trusted(new) is True


def test_carried_over_trusts_only_the_accounts_with_history_from_the_older_site(
    test_client, make_user, make_published, trusting
):
    """D4: "with history" is an account carried over from the older site with
    a dataset it published; an account opened here is reviewed whatever it
    published since."""
    trusting("carried_over")
    with test_client.application.app_context():
        carried = make_user("old@example.com", origin="legacy_v2")
        silent = make_user("quiet@example.com", origin="legacy_v2")
        opened_here = make_user("new@example.com")
        make_published(carried)
        make_published(opened_here)
        service = CurationService()

        assert service.is_trusted(carried) is True
        assert service.is_trusted(silent) is False
        assert service.is_trusted(opened_here) is False


def test_none_trusts_nobody_but_the_curators(
    test_client, make_user, make_published, trusting
):
    trusting("none")
    with test_client.application.app_context():
        author = make_user()
        make_published(author)
        curator = make_user("curator@example.com", role="admin")

        assert CurationService().is_trusted(author) is False
        assert CurationService().is_trusted(curator) is True


def test_an_account_whose_dataset_was_withdrawn_as_spam_is_never_trusted(
    test_client, make_user, make_published, trusting
):
    from splent_io.splent_feature_dataset.models import WithdrawalReason
    from splent_io.splent_feature_dataset.services import DataSetService

    trusting("published")
    with test_client.application.app_context():
        spammer = make_user()
        make_published(spammer, number=1)
        spam = make_published(spammer, title="Spam", number=2)
        DataSetService().withdraw(spam, "Spam.", code=WithdrawalReason.SPAM)

        assert CurationService().is_trusted(spammer) is False


def test_a_trusted_account_publishes_at_once(
    test_client, make_user, make_published, make_draft, provider, trusting
):
    from splent_io.splent_feature_dataset.publishing import PUBLISHED, PublishDataset

    trusting("published")
    with test_client.application.app_context():
        author = make_user()
        make_published(author)
        draft = make_draft(author)

        outcome = PublishDataset().request(draft)

        assert outcome.state == PUBLISHED
    assert provider.calls == ["create", "upload", "publish"]


def test_a_curator_reads_what_waits_for_review_and_nobody_else_does(
    test_client, make_user, make_draft, provider, login, monkeypatch
):
    """An administrator reads everything anyway (dataset's access policy):
    staff who review read what waits, because curation says they review."""
    from splent_io.splent_feature_dataset.lifecycle import DatasetLifecycle

    monkeypatch.setitem(
        test_client.application.config, "CURATION_REVIEWER_ROLES", ["admin", "staff"]
    )
    with test_client.application.app_context():
        draft = make_draft(make_user())
        DatasetLifecycle().submit(draft)
        db.session.commit()
        draft_id = draft.id
        make_user("staff@example.com", role="staff")
        make_user("someone@example.com")

    login("someone@example.com")
    assert test_client.get(f"/datasets/unsynchronized/{draft_id}/").status_code == 404
    test_client.get("/logout")
    login("staff@example.com")
    assert test_client.get(f"/datasets/unsynchronized/{draft_id}/").status_code == 200
