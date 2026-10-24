from splent_framework.repositories.BaseRepository import BaseRepository
from splent_io.splent_feature_curation.models import (
    CurationRequest,
    RequestKind,
    RequestStatus,
)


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
