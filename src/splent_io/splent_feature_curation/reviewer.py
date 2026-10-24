"""curation as the reviewer of dataset's publication policy (PB-8).

dataset asks it two things (policy.PublicationReviewer): whether an account
publishes without review where DATASET_PUBLISH_POLICY is curated, and
whether an account reviews, which lets it read what waits for review.
"""

from splent_io.splent_feature_dataset.policy import PublicationReviewer

from splent_io.splent_feature_curation.services import CurationService, is_reviewer


class CurationReviewer(PublicationReviewer):
    name = "curation"

    def is_trusted(self, user) -> bool:
        return CurationService().is_trusted(user)

    def may_review(self, user) -> bool:
        return is_reviewer(user)
