"""
curation feature configuration.

Reads this feature's environment variables into Flask app.config, which is
what templates and services see. Every value has a working default, so the
feature needs no .env entry to run.

[tool.splent.config_schema] in pyproject.toml declares the type of every
key. A framework that reads it (1.22.0 and later) resolves them itself right
after inject_config, over what this module wrote; an older one leaves them
to this module.

To regenerate from source code: splent feature:inject-config splent_feature_curation
"""

import os

#: Which accounts publish without review (services.TRUST_*).
DEFAULT_TRUSTED_ACCOUNTS = "published"

#: The roles of the accounts that review.
DEFAULT_REVIEWER_ROLES = ("admin",)

TRUE_WORDS = frozenset({"1", "true", "yes", "on"})


def _roles(raw) -> list[str]:
    roles = [role.strip() for role in (raw or "").split(",") if role.strip()]
    return roles or list(DEFAULT_REVIEWER_ROLES)


def inject_config(app):
    app.config.update(
        {
            # none, published or carried_over (D4): who publishes without
            # review where DATASET_PUBLISH_POLICY is curated.
            "CURATION_TRUSTED_ACCOUNTS": os.getenv("CURATION_TRUSTED_ACCOUNTS", "")
            or DEFAULT_TRUSTED_ACCOUNTS,
            # Who reviews: the queue, and what waits in it.
            "CURATION_REVIEWER_ROLES": _roles(os.getenv("CURATION_REVIEWER_ROLES")),
            # Whether the reviewers hear of what is new by mail.
            "CURATION_NOTIFY_REVIEWERS": (
                os.getenv("CURATION_NOTIFY_REVIEWERS", "true").strip().lower()
                in TRUE_WORDS
            ),
        }
    )
