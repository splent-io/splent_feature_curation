"""Template hooks for splent_feature_curation.

- dataset.view.actions, in the actions of a published dataset's page, for
  its owner: the way to ask for its withdrawal, saying why, or, while one
  waits, that it was asked for and the way to take it back. Nothing for
  anybody else: a reviewer and an administrator withdraw from the queue,
  or with dataset's own action.
"""

from flask import render_template
from flask_login import current_user
from markupsafe import Markup

from splent_framework.hooks.template_hooks import register_template_hook


def withdrawal_request(dataset):
    if not (
        getattr(current_user, "is_authenticated", False)
        and dataset.user_id == current_user.id
        and dataset.is_published()
    ):
        return ""
    from splent_io.splent_feature_curation.services import CurationService
    from splent_io.splent_feature_curation.routes import _reasons

    return Markup(
        render_template(
            "hooks/withdrawal_request.html",
            dataset=dataset,
            pending=CurationService().pending_withdrawal(dataset),
            withdrawal_reasons=_reasons(),
        )
    )


register_template_hook("dataset.view.actions", withdrawal_request)
