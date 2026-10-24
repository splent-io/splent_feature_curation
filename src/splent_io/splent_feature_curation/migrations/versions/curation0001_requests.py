"""The requests a reviewer decides on (GV-2, PB-8)

Revision ID: curation0001_requests
Revises:
Create Date: 2026-10-25 01:00:00.000000

One table, curation_request: the publications a curated policy sends to
review and the withdrawals owners ask for (models.py). It points at
dataset's datasets and auth's user, which exist before it (curation =>
dataset in the model). The downgrade drops it, and with it the record of
who decided what: the datasets keep their state, so one waiting for review
stays submitted, and a hub that goes back takes it to a draft with
dataset's cancel-submission, or approves it there.
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "curation0001_requests"
down_revision = None
branch_labels = None
depends_on = None

TABLE = "curation_request"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("dataset_id", sa.Integer(), nullable=False),
        sa.Column("requested_by_id", sa.Integer(), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("withdrawal_code", sa.String(length=32), nullable=True),
        sa.Column(
            "status", sa.String(length=16), server_default="pending", nullable=False
        ),
        sa.Column("decided_by_id", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("decision_note", sa.String(length=500), nullable=True),
        sa.Column("pending_key", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_curation_request_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"],
            ["user.id"],
            name="fk_curation_request_requested_by_id_user",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by_id"],
            ["user.id"],
            name="fk_curation_request_decided_by_id_user",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pending_key"),
    )
    op.create_index(
        op.f("ix_curation_request_dataset_id"), TABLE, ["dataset_id"], unique=False
    )
    op.create_index(op.f("ix_curation_request_status"), TABLE, ["status"], unique=False)


def downgrade():
    # Its indexes go with it: MariaDB refuses to drop the one of dataset_id
    # alone while the foreign key needs it.
    op.drop_table(TABLE)
