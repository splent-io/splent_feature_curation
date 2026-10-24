"""The queue and its decisions (GV-2, PB-8): a publication dataset's curated
policy sends to review, a withdrawal an owner asks for, and what approving
and rejecting them does to the dataset and tells its owner."""

import pytest
from splent_framework.db import db

from splent_io.splent_feature_curation.models import CurationRequest
from splent_io.splent_feature_curation.services import CurationError, CurationService
from splent_io.splent_feature_dataset.models import DataSet
from splent_io.splent_feature_dataset.services import DataSetService


@pytest.fixture
def curator(test_client, make_user):
    with test_client.application.app_context():
        return make_user("curator@example.com", role="admin").id


def _user(user_id):
    from splent_io.splent_feature_auth.models import User

    return db.session.get(User, user_id)


def _submitted(test_client, make_user, make_draft, email="ada@example.com"):
    """A draft of a new account, sent to be published: the policy sends it
    to review."""
    from splent_io.splent_feature_dataset.publishing import SUBMITTED, PublishDataset

    with test_client.application.app_context():
        draft = make_draft(make_user(email))
        assert PublishDataset().request(draft).state == SUBMITTED
        return draft.id


def _request_of(dataset_id, kind="publication") -> CurationRequest:
    return CurationRequest.query.filter_by(dataset_id=dataset_id, kind=kind).one()


def test_a_dataset_sent_to_review_waits_in_the_queue_and_the_reviewers_are_told(
    test_client, make_user, make_draft, provider, mails, curator
):
    dataset_id = _submitted(test_client, make_user, make_draft)

    with test_client.application.app_context():
        [waiting] = CurationService().pending()
        assert (waiting.kind, waiting.dataset_id) == ("publication", dataset_id)
        assert waiting.requested_by.email == "ada@example.com"
        assert waiting.is_pending()
    assert provider.calls == []
    [(to, subject, body)] = mails
    assert to == "curator@example.com"
    assert "waits for review" in subject
    assert '"Some models"' in body


def test_approving_it_publishes_it_and_tells_its_owner(
    test_client, make_user, make_draft, provider, mails, curator
):
    dataset_id = _submitted(test_client, make_user, make_draft)

    with test_client.application.app_context():
        state = CurationService().approve(
            _request_of(dataset_id), _user(curator), note="Welcome."
        )
        dataset = db.session.get(DataSet, dataset_id)
        request = _request_of(dataset_id)

        assert state == "published"
        assert dataset.status == "published"
        assert dataset.provider == "fake"
        assert (request.status, request.decided_by_id) == ("approved", curator)
        assert request.decision_note == "Welcome."
        assert request.pending_key is None
    assert provider.calls == ["create", "upload", "publish"]
    to, subject, body = mails[-1]
    assert to == "ada@example.com"
    assert "approved" in subject
    assert "Welcome." in body


def test_rejecting_it_takes_it_back_to_a_draft_and_says_why(
    test_client, make_user, make_draft, provider, mails, curator
):
    dataset_id = _submitted(test_client, make_user, make_draft)

    with test_client.application.app_context():
        with pytest.raises(CurationError, match="Say why"):
            CurationService().reject(_request_of(dataset_id), _user(curator), " ")
        CurationService().reject(
            _request_of(dataset_id), _user(curator), "Its files are empty."
        )

        assert db.session.get(DataSet, dataset_id).status == "draft"
        assert _request_of(dataset_id).status == "rejected"
    assert provider.calls == []
    to, subject, body = mails[-1]
    assert (to, "Its files are empty." in body) == ("ada@example.com", True)
    assert "not published" in subject


def test_a_draft_sent_again_after_a_rejection_waits_again(
    test_client, make_user, make_draft, provider, mails, curator
):
    from splent_io.splent_feature_dataset.publishing import SUBMITTED, PublishDataset

    dataset_id = _submitted(test_client, make_user, make_draft)
    with test_client.application.app_context():
        CurationService().reject(_request_of(dataset_id), _user(curator), "No.")

        again = PublishDataset().request(db.session.get(DataSet, dataset_id))

        assert again.state == SUBMITTED
        statuses = sorted(
            r.status for r in CurationRequest.query.filter_by(dataset_id=dataset_id)
        )
        assert statuses == ["pending", "rejected"]


def test_what_its_owner_takes_back_leaves_the_queue(
    test_client, make_user, make_draft, provider, mails, curator
):
    dataset_id = _submitted(test_client, make_user, make_draft)

    with test_client.application.app_context():
        DataSetService().cancel_submission(db.session.get(DataSet, dataset_id))

        assert CurationService().pending() == []
        assert _request_of(dataset_id).status == "cancelled"


def test_a_decision_on_a_request_decided_already_is_refused(
    test_client, make_user, make_draft, provider, mails, curator
):
    dataset_id = _submitted(test_client, make_user, make_draft)
    with test_client.application.app_context():
        request = _request_of(dataset_id)
        CurationService().approve(request, _user(curator))

        with pytest.raises(CurationError, match="decided already"):
            CurationService().reject(_request_of(dataset_id), _user(curator), "No.")


def test_only_a_curator_decides(
    test_client, make_user, make_draft, provider, mails, curator
):
    dataset_id = _submitted(test_client, make_user, make_draft)
    with test_client.application.app_context():
        stranger = make_user("stranger@example.com")

        with pytest.raises(CurationError, match="Only a curator"):
            CurationService().approve(_request_of(dataset_id), stranger)

        assert db.session.get(DataSet, dataset_id).status == "submitted"


def test_the_queue_puts_right_what_a_lost_signal_left(
    test_client, make_user, make_draft, provider, mails, curator
):
    """The datasets are the truth: one submitted whose request was never
    opened gets it, and a request whose dataset no longer waits is closed."""
    from splent_io.splent_feature_dataset.lifecycle import DatasetLifecycle

    with test_client.application.app_context():
        orphan = make_draft(make_user())
        DatasetLifecycle().submit(orphan)
        db.session.commit()
        stale = make_draft(make_user("bob@example.com"), title="Taken back")
        DatasetLifecycle().submit(stale)
        db.session.commit()
        CurationService().open_publication_review(stale)
        DatasetLifecycle().back_to_draft(stale)
        db.session.commit()

        waiting = CurationService().pending()

        assert [request.dataset_id for request in waiting] == [orphan.id]
        assert _request_of(stale.id).status == "cancelled"


# ── Withdrawals ──────────────────────────────────────────────────────────────


@pytest.fixture
def published(test_client, make_user, make_published):
    with test_client.application.app_context():
        return make_published(make_user()).id


def _ask(dataset_id, reason="It duplicates another record.", code=None):
    dataset = db.session.get(DataSet, dataset_id)
    return CurationService().request_withdrawal(dataset, dataset.user, reason, code)


def test_an_owner_asks_for_a_withdrawal_and_a_curator_withdraws_it(
    test_client, published, mails, curator
):
    with test_client.application.app_context():
        request = _ask(published, code="duplicate")
        assert mails and "withdrawal waits" in mails[-1][1]

        state = CurationService().approve(request, _user(curator))
        dataset = db.session.get(DataSet, published)

        assert state == "withdrawn"
        assert dataset.status == "withdrawn"
        assert dataset.withdrawal_reason == "duplicate"
        assert dataset.withdrawal_note == "It duplicates another record."
        assert dataset.withdrawn_by_id == curator
    to, subject, body = mails[-1]
    assert to == "ada@example.com"
    assert "withdrawn" in subject
    # Its tombstone answers at its DOI.
    assert (
        test_client.get(f"/doi/10.5072/published.{dataset.user_id}.1/").status_code
        == 410
    )


def test_the_curator_may_rewrite_what_the_tombstone_says(
    test_client, published, mails, curator
):
    with test_client.application.app_context():
        request = _ask(published, reason="my email is in it, sorry, please remove")

        CurationService().approve(
            request,
            _user(curator),
            reason="It held personal data.",
            code="personal_data",
        )
        dataset = db.session.get(DataSet, published)

        assert dataset.withdrawal_note == "It held personal data."
        assert dataset.is_legally_withdrawn()


def test_a_rejected_withdrawal_leaves_it_published(
    test_client, published, mails, curator
):
    with test_client.application.app_context():
        request = _ask(published)

        CurationService().reject(request, _user(curator), "It is cited already.")

        assert db.session.get(DataSet, published).status == "published"
        assert "stays published" in mails[-1][1]


@pytest.mark.parametrize(
    "reason, code, refused",
    [
        ("", None, "Say why"),
        ("Because.", "not_a_reason", "not a reason"),
    ],
)
def test_a_withdrawal_says_why(test_client, published, mails, reason, code, refused):
    with test_client.application.app_context():
        with pytest.raises(CurationError, match=refused):
            _ask(published, reason=reason, code=code)


def test_a_withdrawal_is_asked_for_once_and_taken_back(test_client, published, mails):
    with test_client.application.app_context():
        _ask(published)
        with pytest.raises(CurationError, match="asked for already"):
            _ask(published)

        dataset = db.session.get(DataSet, published)
        CurationService().cancel_withdrawal(dataset, dataset.user)

        assert CurationService().pending_withdrawal(dataset) is None
        assert _ask(published).is_pending()


def test_only_its_owner_asks_and_only_for_a_published_dataset(
    test_client, published, make_user, make_draft, mails
):
    with test_client.application.app_context():
        dataset = db.session.get(DataSet, published)
        with pytest.raises(CurationError, match="Only its owner"):
            CurationService().request_withdrawal(
                dataset, make_user("eve@example.com"), "Mine.", None
            )
        draft = make_draft(dataset.user)
        with pytest.raises(CurationError, match="a draft is deleted"):
            CurationService().request_withdrawal(draft, dataset.user, "Why.", None)
