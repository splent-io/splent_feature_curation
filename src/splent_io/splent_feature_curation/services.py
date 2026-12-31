"""The review queue and its decisions (GV-2, PB-8, D4).

- Who is trusted: the accounts that publish without review where dataset's
  DATASET_PUBLISH_POLICY is curated (CURATION_TRUSTED_ACCOUNTS).
- Who reviews: the accounts whose role is in CURATION_REVIEWER_ROLES.
- The queue: the publications dataset sends to review (it tells, with
  dataset-submitted, signals.py), and the withdrawals the owners of
  published datasets ask for (request_withdrawal).
- The decisions: approve or reject, with a note the owner is mailed. An
  approved publication is published by dataset, in the background, through
  the provider its owner chose (DataSetService.approve_submission); an
  approved withdrawal withdraws the dataset (DataSetService.withdraw), its
  tombstone saying why.

Every change of a dataset goes through dataset's services: curation keeps
the requests and who decided them, never a dataset's state.
"""

import logging
from functools import wraps

from flask import current_app
from sqlalchemy.exc import IntegrityError
from splent_framework.locks import lock
from splent_framework.services.BaseService import BaseService
from splent_framework.services.service_locator import service_proxy
from splent_framework.urls import external_url_for

from splent_io.splent_feature_dataset.fair_metadata import site_publisher
from splent_io.splent_feature_dataset.models import (
    WITHDRAWAL_REASON_LABELS,
    DataSet,
    DatasetStatus,
    WithdrawalReason,
)
from splent_io.splent_feature_dataset.services import DataSetService
from splent_io.splent_feature_curation.models import (
    NOTE_LENGTH,
    CurationRequest,
    RequestKind,
    RequestStatus,
    utcnow,
)
from splent_io.splent_feature_curation.repositories import (
    AccountRepository,
    CurationRequestRepository,
    DatasetRepository,
)

logger = logging.getLogger(__name__)

#: CURATION_TRUSTED_ACCOUNTS: no account, an account with a published
#: dataset, or one carried over from an older site with one (D4).
TRUST_NONE = "none"
TRUST_PUBLISHED = "published"
TRUST_CARRIED_OVER = "carried_over"

#: What auth calls an account carried over from an older site
#: (User.account_origin).
ORIGIN_CARRIED_OVER = "legacy_v2"

#: The reasons a withdrawal says a dataset was abuse: its owner is never
#: trusted again.
ABUSE = (WithdrawalReason.SPAM.value, WithdrawalReason.MALWARE.value)

#: The decisions the history shows, at most.
HISTORY_LENGTH = 50


class CurationError(Exception):
    """A request or a decision that cannot be made, with why, for a person."""


def reviewer_roles() -> tuple[str, ...]:
    roles = current_app.config.get("CURATION_REVIEWER_ROLES") or ("admin",)
    if isinstance(roles, str):
        roles = [role.strip() for role in roles.split(",")]
    return tuple(role for role in roles if role)


def is_reviewer(user) -> bool:
    """Whether ``user`` reviews: signed in, active, and of a reviewer role."""
    return (
        user is not None
        and bool(getattr(user, "is_authenticated", False))
        and bool(getattr(user, "active", False))
        and getattr(user, "role", None) in reviewer_roles()
    )


def _note(text) -> str:
    return (text or "").strip()[:NOTE_LENGTH]


def _one_at_a_time(decide):
    """Two reviewers who decide on the same request at once: the second
    waits, and finds it decided."""

    @wraps(decide)
    def run(self, request, *args, **kwargs):
        with lock(f"curation:{getattr(request, 'id', None)}"):
            return decide(self, request, *args, **kwargs)

    return run


class CurationService(BaseService):
    def __init__(self):
        super().__init__(CurationRequestRepository())
        self.datasets = DatasetRepository()
        self.accounts = AccountRepository()

    @property
    def session(self):
        return self.repository.session

    # ── Who is trusted ───────────────────────────────────────────────────

    def is_trusted(self, user) -> bool:
        """Whether ``user`` publishes without review on a curated hub.

        A reviewer is; an account one of whose datasets was withdrawn as
        spam or malware is not, whatever else it did; otherwise
        CURATION_TRUSTED_ACCOUNTS decides.
        """
        if user is None or getattr(user, "id", None) is None:
            return False
        if is_reviewer(user):
            return True
        if self.datasets.has_withdrawn_for(user.id, ABUSE):
            return False
        rule = current_app.config.get("CURATION_TRUSTED_ACCOUNTS") or TRUST_PUBLISHED
        if rule == TRUST_NONE:
            return False
        if rule == TRUST_CARRIED_OVER and (
            getattr(user, "account_origin", None) != ORIGIN_CARRIED_OVER
        ):
            return False
        return self.datasets.has_published(user.id)

    # ── The queue ────────────────────────────────────────────────────────

    def pending(self) -> list[CurationRequest]:
        """What waits for a reviewer, the oldest first.

        The datasets are the truth: one waiting for review whose request
        was never opened (a listener that failed) gets it now, and a
        request whose dataset no longer waits (taken back while the signal
        was lost) is cancelled.
        """
        self._adopt_submissions()
        requests = []
        for request in self.repository.pending():
            if request.get_kind() is RequestKind.PUBLICATION and (
                request.dataset.get_status() is not DatasetStatus.SUBMITTED
            ):
                self._close(request, RequestStatus.CANCELLED)
                continue
            requests.append(request)
        self.session.commit()
        return requests

    def count_pending(self) -> int:
        return self.repository.count_pending()

    def history(self) -> list[CurationRequest]:
        return self.repository.decided(HISTORY_LENGTH)

    def get(self, request_id: int) -> CurationRequest | None:
        return self.repository.get_by_id(request_id)

    def pending_withdrawal(self, dataset) -> CurationRequest | None:
        return self.repository.pending_for(dataset.id, RequestKind.WITHDRAWAL)

    def requests_of(self, dataset) -> list[CurationRequest]:
        return self.repository.of_dataset(dataset.id)

    def _adopt_submissions(self) -> None:
        for dataset in self.datasets.submitted():
            if self.repository.pending_for(dataset.id, RequestKind.PUBLICATION) is None:
                self._open(RequestKind.PUBLICATION, dataset, dataset.user)

    # ── What opens a request ─────────────────────────────────────────────

    def open_publication_review(self, dataset) -> CurationRequest:
        """``dataset`` was sent to review (dataset-submitted): its request,
        and the reviewers told."""
        request = self.repository.pending_for(dataset.id, RequestKind.PUBLICATION)
        if request is not None:
            return request
        request = self._open(RequestKind.PUBLICATION, dataset, dataset.user)
        self.session.commit()
        self._tell_reviewers(request)
        return request

    def cancel_publication_review(self, dataset) -> None:
        """Its owner took ``dataset`` back to a draft before anybody decided
        (dataset-submission-cancelled)."""
        request = self.repository.pending_for(dataset.id, RequestKind.PUBLICATION)
        if request is not None:
            self._close(request, RequestStatus.CANCELLED)
            self.session.commit()

    def withdrawable(self, dataset_id: int, user) -> DataSet | None:
        """The dataset ``dataset_id`` when ``user`` owns it and it is
        published."""
        dataset = self.datasets.get_by_id(dataset_id)
        if dataset is None or dataset.user_id != user.id:
            return None
        return dataset if dataset.is_published() else None

    def request_withdrawal(self, dataset, user, reason, code=None) -> CurationRequest:
        """The owner of ``dataset``, published, asks for it to be withdrawn,
        saying why (``reason``) and what kind of reason (``code``, one of
        dataset's WithdrawalReason, author_request when it says none)."""
        if dataset.user_id != getattr(user, "id", None):
            raise CurationError("Only its owner asks for a dataset to be withdrawn.")
        if not dataset.is_published():
            raise CurationError(
                "Only a published dataset is withdrawn; a draft is deleted."
            )
        reason = _note(reason)
        if not reason:
            raise CurationError(
                "Say why the dataset is to be withdrawn: a curator reads it, and "
                "its tombstone may show it."
            )
        try:
            code = WithdrawalReason(code or WithdrawalReason.AUTHOR_REQUEST)
        except ValueError as exc:
            raise CurationError(
                "That is not a reason a dataset is withdrawn for."
            ) from exc
        if self.pending_withdrawal(dataset) is not None:
            raise CurationError(
                "Its withdrawal was asked for already: a curator decides on it."
            )
        request = self._open(
            RequestKind.WITHDRAWAL, dataset, user, reason=reason, code=code.value
        )
        try:
            self.session.commit()
        except IntegrityError as exc:
            # The same request sent twice at once: the other one is it.
            self.session.rollback()
            raise CurationError(
                "Its withdrawal was asked for already: a curator decides on it."
            ) from exc
        logger.info(
            "[CURATION] Withdrawal of dataset %s asked for by %s", dataset.id, user.id
        )
        self._tell_reviewers(request)
        return request

    def cancel_withdrawal(self, dataset, user) -> None:
        """Its owner takes back the withdrawal it asked for."""
        request = self.pending_withdrawal(dataset)
        if request is None or request.requested_by_id != getattr(user, "id", None):
            raise CurationError("There is no withdrawal of yours to take back.")
        self._close(request, RequestStatus.CANCELLED)
        self.session.commit()

    def _open(self, kind, dataset, user, reason=None, code=None) -> CurationRequest:
        request = CurationRequest(
            kind=RequestKind(kind).value,
            dataset_id=dataset.id,
            requested_by_id=getattr(user, "id", None),
            requested_at=utcnow(),
            reason=reason,
            withdrawal_code=code,
            status=RequestStatus.PENDING.value,
            pending_key=CurationRequest.key_for(kind, dataset.id),
        )
        self.session.add(request)
        self.session.flush()
        return request

    @staticmethod
    def _close(request, status, reviewer=None, note=None) -> None:
        request.status = RequestStatus(status).value
        request.pending_key = None
        request.decided_at = utcnow()
        request.decided_by_id = getattr(reviewer, "id", None)
        request.decision_note = _note(note) or None

    # ── The decisions ────────────────────────────────────────────────────

    @_one_at_a_time
    def approve(self, request, reviewer, note=None, reason=None, code=None):
        """Approve ``request``. A publication is published as it was sent,
        in the background; a withdrawal withdraws the dataset, its
        tombstone showing ``reason`` (the owner's, unless the reviewer
        rewrote it) under ``code``. The owner is mailed. Answers what
        happened, for the reviewer: published, publishing, approved
        (waiting for publication to open) or withdrawn."""
        self._check_decidable(request, reviewer)
        dataset = request.dataset
        if request.get_kind() is RequestKind.PUBLICATION:
            if dataset.get_status() is not DatasetStatus.SUBMITTED:
                self._close(request, RequestStatus.CANCELLED)
                self.session.commit()
                raise CurationError(
                    "This dataset no longer waits for review: its owner took it back."
                )
            outcome = DataSetService().approve_submission(dataset, actor=reviewer)
            state = outcome.state
        else:
            if not dataset.is_published():
                self._close(request, RequestStatus.CANCELLED)
                self.session.commit()
                raise CurationError("This dataset is not published any more.")
            reason = _note(reason) or request.reason
            try:
                code = WithdrawalReason(code or request.withdrawal_code)
            except ValueError as exc:
                raise CurationError(
                    "That is not a reason a dataset is withdrawn for."
                ) from exc
            DataSetService().withdraw(dataset, reason, code=code, actor=reviewer)
            state = "withdrawn"
        request = self.get(request.id)
        self._close(request, RequestStatus.APPROVED, reviewer, note)
        self.session.commit()
        logger.info(
            "[CURATION] Request %s (%s of dataset %s) approved by %s",
            request.id,
            request.kind,
            request.dataset_id,
            reviewer.id,
        )
        self._tell_owner(request, state)
        return state

    @_one_at_a_time
    def reject(self, request, reviewer, note):
        """Reject ``request``, saying why (``note``, which the owner is
        mailed). A publication goes back to a draft its owner changes and
        sends again; a withdrawal leaves the dataset published."""
        self._check_decidable(request, reviewer)
        note = _note(note)
        if not note:
            raise CurationError("Say why it is rejected: its owner is told.")
        dataset = request.dataset
        if request.get_kind() is RequestKind.PUBLICATION:
            if dataset.get_status() is DatasetStatus.SUBMITTED:
                DataSetService().reject_submission(dataset, actor=reviewer)
        request = self.get(request.id)
        self._close(request, RequestStatus.REJECTED, reviewer, note)
        self.session.commit()
        logger.info(
            "[CURATION] Request %s (%s of dataset %s) rejected by %s",
            request.id,
            request.kind,
            request.dataset_id,
            reviewer.id,
        )
        self._tell_owner(request, "rejected")

    @staticmethod
    def _check_decidable(request, reviewer) -> None:
        if request is None or not request.is_pending():
            raise CurationError("This request was decided already.")
        if not is_reviewer(reviewer):
            raise CurationError("Only a curator decides on it.")

    # ── Mail ─────────────────────────────────────────────────────────────

    def _tell_reviewers(self, request) -> None:
        """Mail the reviewers that ``request`` waits for them, when the
        product says so and has mail. Best effort: the request is kept
        whether or not the mail goes."""
        if not current_app.config.get("CURATION_NOTIFY_REVIEWERS", True):
            return
        mail = _mail()
        if mail is None:
            return
        addresses = sorted(
            {
                account.email
                for account in self.accounts.with_role(reviewer_roles())
                if account.email and account.active
            }
        )
        if not addresses:
            return
        site = site_publisher().name
        title = request.dataset.ds_meta_data.title
        if request.get_kind() is RequestKind.PUBLICATION:
            subject = f"A dataset waits for review on {site}"
            body = f'"{title}" was sent to be published, and waits for a curator.'
        else:
            subject = f"A withdrawal waits for review on {site}"
            body = (
                f'The owner of "{title}" asks for it to be withdrawn: {request.reason}'
            )
        link = _link("curation.admin_request", request_id=request.id)
        if link:
            body += f"\n\nReview it: {link}"
        for address in addresses:
            _send(mail, address, subject, body)

    def _tell_owner(self, request, state) -> None:
        """Mail the owner of the dataset what was decided, and the note."""
        mail = _mail()
        owner = request.dataset.user if request.dataset else None
        if mail is None or owner is None or not owner.email:
            return
        site = site_publisher().name
        title = request.dataset.ds_meta_data.title
        note = (
            f"\n\nThe curator says: {request.decision_note}"
            if request.decision_note
            else ""
        )
        if request.get_kind() is RequestKind.PUBLICATION:
            if state == "rejected":
                subject = f"Your dataset was not published on {site}"
                body = (
                    f'A curator did not approve "{title}". It is a draft again: '
                    "change it, and send it again."
                )
            else:
                subject = f"Your dataset was approved on {site}"
                body = {
                    "published": f'A curator approved "{title}", and it is published.',
                    "approved": (
                        f'A curator approved "{title}". It is published as soon as '
                        f"{site} publishes again."
                    ),
                }.get(state, f'A curator approved "{title}": it is being published.')
        elif state == "rejected":
            subject = f"Your dataset stays published on {site}"
            body = f'A curator did not withdraw "{title}": it stays published.'
        else:
            subject = f"Your dataset was withdrawn from {site}"
            label = WITHDRAWAL_REASON_LABELS.get(
                WithdrawalReason(request.dataset.withdrawal_reason), "Withdrawn"
            )
            body = (
                f'"{title}" was withdrawn, as you asked ({label.lower()}). Its DOI '
                "stays, and shows how to cite it and why it went."
            )
        _send(mail, owner.email, subject, body + note)


def _mail():
    """The product's MailService, or None without the mail feature."""
    try:
        return service_proxy("MailService")._get_current_object()
    except KeyError:
        return None


def _send(mail, address, subject, body) -> None:
    try:
        # Its links open the panel or the dataset, and carry no secret.
        mail.send(address, subject, body, sensitive=False)
    except Exception as exc:  # noqa: BLE001 - a decision is not undone by a mail
        logger.warning("[CURATION] Could not mail %s: %s", address, exc)


def _link(endpoint, **values) -> str | None:
    """An absolute link for a mail, or None where none can be built (a
    command without SERVER_NAME)."""
    try:
        return external_url_for(endpoint, **values)
    except RuntimeError:
        return None
