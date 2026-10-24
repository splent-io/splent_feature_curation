"""What curation keeps: a request a reviewer decides on (GV-2).

One table for the two kinds of request, so the reviewers have one queue:

- ``publication``: a dataset its owner sent to be published, on a hub whose
  DATASET_PUBLISH_POLICY is curated and that does not trust the account
  (dataset's policy.py). It opens when the dataset is submitted
  (dataset-submitted), and the dataset waits, submitted, for the decision.
- ``withdrawal``: the owner of a published dataset asks for it to be taken
  down, saying why. Only a reviewer withdraws it (dataset's
  DataSetService.withdraw): its DOI is permanent, and its tombstone says why
  it went for good.

A request is pending until a reviewer approves or rejects it, with a note
the owner is mailed, or until it no longer applies (cancelled: the owner
took the dataset back to a draft, or the request back).
"""

from datetime import datetime, timezone
from enum import Enum

from splent_framework.db import db


def utcnow() -> datetime:
    """Now, in UTC, without the zone, the way the DateTime columns keep it."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RequestKind(str, Enum):
    PUBLICATION = "publication"
    WITHDRAWAL = "withdrawal"


class RequestStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    # It no longer applies: the dataset went back to a draft, or its owner
    # took the request back.
    CANCELLED = "cancelled"


#: What the pages call each kind and each status.
KIND_LABELS = {
    RequestKind.PUBLICATION: "Publication",
    RequestKind.WITHDRAWAL: "Withdrawal",
}
STATUS_LABELS = {
    RequestStatus.PENDING: "Pending",
    RequestStatus.APPROVED: "Approved",
    RequestStatus.REJECTED: "Rejected",
    RequestStatus.CANCELLED: "Cancelled",
}

#: The longest note a reviewer or an owner writes: what the tombstone of a
#: withdrawn dataset shows (datasets.withdrawal_note) holds as much.
NOTE_LENGTH = 500


class CurationRequest(db.Model):
    __tablename__ = "curation_request"

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(16), nullable=False)
    # A draft that is deleted takes its requests with it; a published dataset
    # is never deleted (dataset's DL-2), so its requests stay.
    dataset_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "datasets.id",
            ondelete="CASCADE",
            name="fk_curation_request_dataset_id_datasets",
        ),
        nullable=False,
        index=True,
    )
    requested_by_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "user.id",
            ondelete="SET NULL",
            name="fk_curation_request_requested_by_id_user",
        ),
        nullable=True,
    )
    requested_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # A withdrawal's: why the owner asks, and the kind of reason, one of
    # dataset's WithdrawalReason.
    reason = db.Column(db.String(NOTE_LENGTH), nullable=True)
    withdrawal_code = db.Column(db.String(32), nullable=True)

    status = db.Column(
        db.String(16),
        nullable=False,
        default=RequestStatus.PENDING.value,
        server_default=RequestStatus.PENDING.value,
        index=True,
    )
    decided_by_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "user.id",
            ondelete="SET NULL",
            name="fk_curation_request_decided_by_id_user",
        ),
        nullable=True,
    )
    decided_at = db.Column(db.DateTime, nullable=True)
    # What the reviewer told the owner: why it was rejected, or a word on
    # the approval.
    decision_note = db.Column(db.String(NOTE_LENGTH), nullable=True)
    # "<kind>:<dataset id>" while it is pending, empty once decided: the
    # unique key that keeps a dataset to one pending request of each kind,
    # whoever opens it at the same time.
    pending_key = db.Column(db.String(64), nullable=True, unique=True)

    # No backrefs: dataset and auth do not know curation exists.
    dataset = db.relationship("DataSet", foreign_keys=[dataset_id])
    requested_by = db.relationship("User", foreign_keys=[requested_by_id])
    decided_by = db.relationship("User", foreign_keys=[decided_by_id])

    @staticmethod
    def key_for(kind: RequestKind, dataset_id: int) -> str:
        return f"{RequestKind(kind).value}:{dataset_id}"

    def get_kind(self) -> RequestKind:
        return RequestKind(self.kind)

    def get_status(self) -> RequestStatus:
        return RequestStatus(self.status)

    def is_pending(self) -> bool:
        return self.get_status() is RequestStatus.PENDING

    def kind_label(self) -> str:
        return KIND_LABELS[self.get_kind()]

    def status_label(self) -> str:
        return STATUS_LABELS[self.get_status()]

    def __repr__(self):
        return f"CurationRequest<{self.id} {self.kind} dataset={self.dataset_id} {self.status}>"
