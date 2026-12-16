"""R1: every Alembic revision must survive upgrade head -> downgrade below it -> upgrade head
with an identical schema. Runs on the test database only; the next DB test reseeds it."""

import pytest
from app import db as dbmod
from migration_utils import alembic, current, revisions, round_trip

pytestmark = pytest.mark.migrations

REVISIONS = revisions()


def test_single_linear_history():
    assert REVISIONS, "no Alembic revisions found"
    assert REVISIONS[0][1] is None, "the first revision must start from base"


@pytest.mark.parametrize("revision,down_revision", REVISIONS, ids=[r for r, _ in REVISIONS])
def test_round_trip(test_db_url, revision, down_revision):
    dbmod.engine().dispose()  # no pooled connections may hold locks while tables are dropped
    diffs = round_trip(test_db_url, revision, down_revision)
    assert not diffs, f"schema differs after downgrade/upgrade of {revision}:\n" + "\n".join(diffs)
    assert current(test_db_url) == REVISIONS[-1][0]


def test_head_is_current_after_round_trips(test_db_url):
    alembic(test_db_url, "upgrade", "head")
    assert current(test_db_url) == REVISIONS[-1][0]
