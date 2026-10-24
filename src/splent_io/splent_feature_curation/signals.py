"""What curation hears from dataset (PB-8): a dataset the hub's policy sent
to review opens its request, and one its owner took back closes it. The
datasets stay the truth, so a request a lost signal did not open or close
is put right when the queue is read (CurationService.pending)."""

import logging

from splent_framework.signals.signal_utils import connect_signal

logger = logging.getLogger(__name__)


@connect_signal("dataset-submitted", "splent_feature_curation")
def open_the_review(sender, dataset, **kwargs):
    from splent_io.splent_feature_curation.services import CurationService

    CurationService().open_publication_review(dataset)


@connect_signal("dataset-submission-cancelled", "splent_feature_curation")
def close_the_review(sender, dataset, **kwargs):
    from splent_io.splent_feature_curation.services import CurationService

    CurationService().cancel_publication_review(dataset)
