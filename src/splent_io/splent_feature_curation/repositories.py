from splent_framework.repositories.BaseRepository import BaseRepository
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_curation.models import (
    CurationRequest,
    RequestKind,
    RequestStatus,
)
from splent_io.splent_feature_dataset.models import DataSet, DatasetStatus


class CurationRequestRepository(BaseRepository):
    def __init__(self):
        super().__init__(CurationRequest)

    def pending(self) -> list[CurationRequest]:
        """What waits for a reviewer, the oldest first."""
        return (
            self.model.query.filter_by(status=RequestStatus.PENDING.value)
            .order_by(self.model.requested_at, self.model.id)
            .all()
        )

    def count_pending(self) -> int:
        return self.model.query.filter_by(status=RequestStatus.PENDING.value).count()

    def decided(self, limit: int) -> list[CurationRequest]:
        """The latest decisions, the newest first: approved, rejected and
        cancelled."""
        return (
            self.model.query.filter(self.model.status != RequestStatus.PENDING.value)
            .order_by(self.model.decided_at.desc(), self.model.id.desc())
            .limit(limit)
            .all()
        )

    def pending_for(self, dataset_id: int, kind: RequestKind) -> CurationRequest | None:
        return self.model.query.filter_by(
            pending_key=CurationRequest.key_for(kind, dataset_id)
        ).first()

    def of_dataset(self, dataset_id: int) -> list[CurationRequest]:
        """Every request about ``dataset_id``, the newest first."""
        return (
            self.model.query.filter_by(dataset_id=dataset_id)
            .order_by(self.model.requested_at.desc(), self.model.id.desc())
            .all()
        )


class DatasetRepository(BaseRepository):
    def __init__(self):
        super().__init__(DataSet)

    def submitted(self) -> list[DataSet]:
        """Those that wait for review."""
        return DataSet.query.filter(
            DataSet.status == DatasetStatus.SUBMITTED.value
        ).all()

    def has_withdrawn_for(self, user_id: int, reasons) -> bool:
        """Whether a dataset of ``user_id`` was withdrawn for one of
        ``reasons``."""
        withdrawn = DataSet.query.filter(
            DataSet.user_id == user_id,
            DataSet.status == DatasetStatus.WITHDRAWN.value,
            DataSet.withdrawal_reason.in_(reasons),
        )
        return withdrawn.first() is not None

    def has_published(self, user_id: int) -> bool:
        published = (DatasetStatus.PUBLISHED.value, DatasetStatus.SYNC_PENDING.value)
        owned = DataSet.query.filter(
            DataSet.user_id == user_id, DataSet.status.in_(published)
        )
        return owned.first() is not None


class AccountRepository(BaseRepository):
    def __init__(self):
        super().__init__(User)

    def with_role(self, roles) -> list[User]:
        return User.query.filter(User.role.in_(roles)).all()
