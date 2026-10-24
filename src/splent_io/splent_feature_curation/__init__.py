"""Curation: what a hub reviews before it acts (GV-2, PB-8, D4).

- The reviewer of dataset's publication policy (reviewer.py): on a hub
  whose DATASET_PUBLISH_POLICY is curated, an account it does not trust
  (CURATION_TRUSTED_ACCOUNTS) sends its dataset to review, and a reviewer
  approves it before it is published.
- The withdrawals the owners of published datasets ask for, from the
  dataset's page (hooks.py): a reviewer approves them, and the dataset is
  withdrawn with its tombstone.
- The queue, in the panel's Administration section, for the accounts whose
  role is in CURATION_REVIEWER_ROLES (routes.py), with the count of what
  waits on its menu entry; and a mail to the reviewers when something new
  waits, and to the owner when it is decided.
"""

from flask_babel import lazy_gettext as _l
from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.decorators.decorators import register_access_policy
from splent_framework.nav.menu_registry import register_menu_item
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_dataset.policy import register_publication_reviewer
from splent_io.splent_feature_curation.reviewer import CurationReviewer
from splent_io.splent_feature_curation.services import CurationService, is_reviewer

curation_bp = create_blueprint(__name__)

#: The endpoints of the review screens, which the reviewers alone open.
ADMIN_ENDPOINTS = "curation.admin"


def init_feature(app):
    register_service(app, "CurationService", CurationService)
    # The one reviewer dataset asks (policy.py): whom to trust, who reviews.
    register_publication_reviewer(app, CurationReviewer)
    # The roles that review are the product's (CURATION_REVIEWER_ROLES),
    # so they are not written on the views: this decides who opens them,
    # and the menu entry follows it.
    register_access_policy(ADMIN_ENDPOINTS, _reviewers_only)
    _register_menu()


def _reviewers_only(user, endpoint, view_args) -> bool:
    return is_reviewer(user)


def _pending_count():
    return CurationService().count_pending()


def _register_menu():
    """The queue's entry in the panel's Administration section, with the
    count of what waits on it."""
    register_menu_item(
        "curation",
        _l("Curation"),
        endpoint="curation.admin_queue",
        icon="check-square",
        section="admin",
        order=40,
        badge=_pending_count,
        match=ADMIN_ENDPOINTS,
    )


def inject_context_vars(app):
    return {}
