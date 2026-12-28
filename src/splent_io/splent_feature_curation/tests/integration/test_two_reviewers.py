"""Two reviewers open the same request and decide on it at once."""

import threading

from splent_framework.db import db

from splent_io.splent_feature_curation.models import CurationRequest
from splent_io.splent_feature_curation.services import CurationError, CurationService
from splent_io.splent_feature_dataset.models import DataSet


def test_the_first_decision_stands(
    test_client, make_user, make_draft, provider, mails, monkeypatch
):
    """The second closed the request again over the first: a dataset that was
    published stood in the history as cancelled, or as rejected."""
    from splent_io.splent_feature_auth.models import User
    from splent_io.splent_feature_dataset.publishing import PublishDataset

    app = test_client.application
    with app.app_context():
        curators = [make_user(f"curator{i}@example.com", role="admin").id for i in "12"]
        draft = make_draft(make_user())
        PublishDataset().request(draft)
        dataset_id = draft.id
        request_id = CurationRequest.query.one().id

    # Both have seen that the request waits before either goes on.
    both = threading.Barrier(2)
    check = CurationService._check_decidable

    def seen(request, reviewer):
        check(request, reviewer)
        try:
            both.wait(1)
        except threading.BrokenBarrierError:
            pass

    monkeypatch.setattr(CurationService, "_check_decidable", staticmethod(seen))
    out = {}

    def decide(name, curator_id):
        with app.app_context():
            service, curator = CurationService(), db.session.get(User, curator_id)
            request = service.get(request_id)
            try:
                if name == "approve":
                    service.approve(request, curator)
                else:
                    service.reject(request, curator, "No.")
                out[name] = "done"
            except CurationError as exc:
                out[name] = str(exc)
            finally:
                db.session.remove()

    threads = [
        threading.Thread(target=decide, args=pair)
        for pair in zip(("approve", "reject"), curators)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)

    assert sorted(out.values()) == ["This request was decided already.", "done"], out
    with app.app_context():
        dataset = db.session.get(DataSet, dataset_id).status
        request = db.session.get(CurationRequest, request_id).status
    approved = out["approve"] == "done"
    assert (dataset, request) == (
        ("published", "approved") if approved else ("draft", "rejected")
    )
