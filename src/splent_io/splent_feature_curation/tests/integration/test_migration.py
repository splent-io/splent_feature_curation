"""curation0001_requests against the test database, on the tables as they
are before curation exists (dataset's and auth's, with their rows): up,
down and up again, and the table it makes is the one the model says. The
tables go back to what the models say when the test ends."""

import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from splent_framework.db import db
from splent_framework.fixtures.fixtures import _reset_db

from splent_io.splent_feature_curation.models import CurationRequest

VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"


def _load(filename):
    spec = importlib.util.spec_from_file_location(
        f"{filename[:-3]}_under_test", VERSIONS / filename
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load("curation0001_requests.py")


def _run(step):
    # The ORM session lets go of the tables first, or MariaDB makes the DDL
    # wait for it.
    db.session.remove()
    with db.engine.connect() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(MIGRATION, step)()
        connection.commit()


def _execute(sql, **params):
    with db.engine.begin() as connection:
        return connection.execute(sa.text(sql), params)


def _tables():
    return set(sa.inspect(db.engine).get_table_names())


@pytest.fixture
def before_curation(test_app, make_user, make_draft, make_published, tmp_path):
    """The database as a hub has it before it installs curation: an owner,
    a draft and a published dataset, and no curation_request."""
    with test_app.app_context():
        _reset_db()
        owner = make_user()
        ids = {
            "owner": owner.id,
            "draft": make_draft(owner).id,
            "published": make_published(owner).id,
        }
        db.session.remove()
        _execute(f"DROP TABLE `{MIGRATION.TABLE}`")
        yield ids
        _reset_db()


def _insert(dataset_id, user_id, kind="publication", key=None):
    _execute(
        f"INSERT INTO {MIGRATION.TABLE} (kind, dataset_id, requested_by_id, "
        "requested_at, status, pending_key) "
        "VALUES (:kind, :dataset, :user, NOW(), 'pending', :key)",
        kind=kind,
        dataset=dataset_id,
        user=user_id,
        key=key,
    )


def test_the_upgrade_makes_the_table_the_model_says(before_curation):
    _run("upgrade")

    inspector = sa.inspect(db.engine)
    columns = {c["name"]: c for c in inspector.get_columns(MIGRATION.TABLE)}
    model = {c.name: c for c in CurationRequest.__table__.columns}
    assert set(columns) == set(model)
    for name, column in model.items():
        assert columns[name]["nullable"] == column.nullable, name
    foreign = {
        fk["name"]: (fk["referred_table"], fk["options"].get("ondelete"))
        for fk in inspector.get_foreign_keys(MIGRATION.TABLE)
    }
    assert foreign == {
        "fk_curation_request_dataset_id_datasets": ("datasets", "CASCADE"),
        "fk_curation_request_requested_by_id_user": ("user", "SET NULL"),
        "fk_curation_request_decided_by_id_user": ("user", "SET NULL"),
    }


def test_a_dataset_keeps_one_pending_request_of_each_kind(before_curation):
    _run("upgrade")
    dataset, owner = before_curation["published"], before_curation["owner"]
    _insert(dataset, owner, "withdrawal", key=f"withdrawal:{dataset}")
    # A decided one leaves its key empty: as many as there were.
    _insert(dataset, owner, "withdrawal")
    _insert(dataset, owner, "withdrawal")

    with pytest.raises(sa.exc.IntegrityError):
        _insert(dataset, owner, "withdrawal", key=f"withdrawal:{dataset}")


def test_a_deleted_draft_takes_its_requests_and_the_others_stay(before_curation):
    _run("upgrade")
    ids = before_curation
    _insert(ids["draft"], ids["owner"])
    _insert(ids["published"], ids["owner"], "withdrawal")

    from splent_io.splent_feature_dataset.models import DataSet
    from splent_io.splent_feature_dataset.services import DataSetService

    DataSetService().delete_dataset(db.session.get(DataSet, ids["draft"]))

    left = _execute(f"SELECT dataset_id FROM {MIGRATION.TABLE}").scalars().all()
    assert left == [ids["published"]]


def test_the_downgrade_drops_it_and_the_datasets_stay(before_curation):
    _run("upgrade")
    _insert(before_curation["draft"], before_curation["owner"])

    _run("downgrade")

    assert MIGRATION.TABLE not in _tables()
    statuses = _execute("SELECT status FROM datasets ORDER BY id").scalars().all()
    assert statuses == ["draft", "published"]

    _run("upgrade")
    assert MIGRATION.TABLE in _tables()
