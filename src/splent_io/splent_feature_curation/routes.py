"""The review screens, and what an owner asks for from a dataset's page.

The screens under /admin/curation are the reviewers' alone: the access
policy registered in __init__.py lets in the accounts whose role is in
CURATION_REVIEWER_ROLES, and role_required() refuses everybody else.

- /admin/curation: what waits, the oldest first, and the latest decisions.
- /admin/curation/<id>: one request, with the dataset it is about, and its
  approve and reject forms.
- /datasets/<id>/withdrawal-request: the owner of a published dataset asks
  for it to be withdrawn, saying why; and takes it back while it waits.
"""

from flask import abort, flash, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user
from splent_framework.decorators.decorators import role_required

from splent_io.splent_feature_auth.decorators import login_required
from splent_io.splent_feature_curation import curation_bp
from splent_io.splent_feature_curation.models import RequestKind
from splent_io.splent_feature_curation.services import CurationError, CurationService
from splent_io.splent_feature_dataset.models import (
    WITHDRAWAL_REASON_LABELS,
    DataSet,
)

#: What the approval of a publication says it led to.
APPROVED_AS = {
    "published": "Approved: the dataset is published.",
    "publishing": "Approved: the dataset is being published.",
    "approved": (
        "Approved: the dataset is published as soon as publication opens "
        "(publication-reconcile starts it)."
    ),
    "failed": (
        "Approved, and its publication did not end: its owner sees why on My "
        "datasets, and sending it again brings it back here."
    ),
    "withdrawn": "Approved: the dataset is withdrawn, and its DOI shows its tombstone.",
}


def _reasons():
    return [(reason.value, label) for reason, label in WITHDRAWAL_REASON_LABELS.items()]


def _request_or_404(request_id):
    found = CurationService().get(request_id)
    if found is None:
        abort(404)
    return found


# ── The reviewers' screens ───────────────────────────────────────────────────


@curation_bp.route("/admin/curation", methods=["GET"])
@role_required()
def admin_queue():
    service = CurationService()
    return render_template(
        "curation/admin/queue.html",
        pending=service.pending(),
        history=service.history(),
        RequestKind=RequestKind,
    )


@curation_bp.route("/admin/curation/<int:request_id>", methods=["GET"])
@role_required()
def admin_request(request_id):
    found = _request_or_404(request_id)
    return render_template(
        "curation/admin/request.html",
        item=found,
        dataset=found.dataset,
        earlier=[
            other
            for other in CurationService().requests_of(found.dataset)
            if other.id != found.id
        ],
        withdrawal_reasons=_reasons(),
        RequestKind=RequestKind,
    )


@curation_bp.route("/admin/curation/<int:request_id>/approve", methods=["POST"])
@role_required()
def admin_approve(request_id):
    found = _request_or_404(request_id)
    try:
        state = CurationService().approve(
            found,
            current_user._get_current_object(),
            note=request.form.get("note"),
            reason=request.form.get("reason"),
            code=request.form.get("code"),
        )
    except CurationError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("curation.admin_request", request_id=request_id))
    flash(APPROVED_AS.get(state, "Approved."), "success")
    return redirect(url_for("curation.admin_queue"))


@curation_bp.route("/admin/curation/<int:request_id>/reject", methods=["POST"])
@role_required()
def admin_reject(request_id):
    found = _request_or_404(request_id)
    try:
        CurationService().reject(
            found, current_user._get_current_object(), request.form.get("note")
        )
    except CurationError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("curation.admin_request", request_id=request_id))
    flash(_("Rejected: its owner is told why."), "success")
    return redirect(url_for("curation.admin_queue"))


# ── The owner's ──────────────────────────────────────────────────────────────


def _own_published_or_404(dataset_id) -> DataSet:
    """The signed-in account's published dataset ``dataset_id``. Anything
    else is a 404, so an id gives nothing away."""
    from splent_framework.db import db

    dataset = db.session.get(DataSet, dataset_id)
    if dataset is None or dataset.user_id != current_user.id:
        abort(404)
    if not dataset.is_published():
        abort(404)
    return dataset


def _back_to(dataset):
    return redirect(dataset.get_uvlhub_doi_path())


@curation_bp.route("/datasets/<int:dataset_id>/withdrawal-request", methods=["POST"])
@login_required
def request_withdrawal(dataset_id):
    dataset = _own_published_or_404(dataset_id)
    try:
        CurationService().request_withdrawal(
            dataset,
            current_user._get_current_object(),
            request.form.get("reason"),
            request.form.get("code") or None,
        )
    except CurationError as exc:
        flash(str(exc), "danger")
    else:
        flash(
            _(
                "Its withdrawal was asked for: a curator decides on it, and you are "
                "told by mail."
            ),
            "success",
        )
    return _back_to(dataset)


@curation_bp.route(
    "/datasets/<int:dataset_id>/withdrawal-request/cancel", methods=["POST"]
)
@login_required
def cancel_withdrawal_request(dataset_id):
    dataset = _own_published_or_404(dataset_id)
    try:
        CurationService().cancel_withdrawal(dataset, current_user._get_current_object())
    except CurationError as exc:
        flash(str(exc), "danger")
    else:
        flash(_("You took the request back: the dataset stays published."), "success")
    return _back_to(dataset)
