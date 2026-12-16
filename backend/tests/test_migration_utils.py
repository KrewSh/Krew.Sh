"""Tests for the R1 tooling itself: the test-database guard and schema-snapshot completeness."""

import pytest
from sqlalchemy import create_engine, text
import migration_utils as mu

pytestmark = pytest.mark.migrations

# ------------------------------------------------------------------ database guard

UNSAFE_URLS = [
    "postgresql+psycopg://fovea:fovea@localhost:5433/fovea",            # main application database
    "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval",       # evaluation database
    "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_testing",    # "test" inside the name is not enough
    "postgresql+psycopg://fovea:fovea@localhost:5433/test",             # no prefix: not a dedicated *_test database
    "postgresql+psycopg://fovea:fovea@localhost:5433/prod_test_backup",  # contains _test but is not allowlisted
    "postgresql+psycopg://fovea:fovea@localhost:5433/other_test",       # ends in _test but is not allowlisted
    "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval_test",  # ends in _test but is not allowlisted
    "postgresql+psycopg://fovea:fovea@localhost:5433/FOVEA_TEST",       # allowlist match is exact (case-sensitive)
    "postgresql+psycopg://fovea:fovea@localhost:5433/",                 # no database name
    "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_test?dbname=fovea",   # query parameter redirects libpq
    "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_test?service=prod",  # service file could redirect
    "sqlite:///fovea_test",                                            # not PostgreSQL
    "not a database url",
]


@pytest.fixture
def no_side_effects(monkeypatch):
    """Fails the test if any Alembic command or database connection is attempted."""
    calls = []
    monkeypatch.setattr(mu.subprocess, "run", lambda *a, **k: calls.append(("subprocess", a)) or pytest.fail("migration command executed"))
    monkeypatch.setattr(mu, "_current_database", lambda url: calls.append(("connect", url)) or pytest.fail("database connection attempted"))
    return calls


@pytest.mark.parametrize("url", UNSAFE_URLS)
def test_round_trip_refuses_non_test_database_before_any_command(url, no_side_effects):
    with pytest.raises(mu.UnsafeDatabaseError):
        mu.round_trip(url, "e1b42fd0e2d7", None)
    assert no_side_effects == []


@pytest.mark.parametrize("url", UNSAFE_URLS)
def test_alembic_downgrade_refuses_non_test_database(url, no_side_effects):
    with pytest.raises(mu.UnsafeDatabaseError):
        mu.alembic(url, "downgrade", "base")
    assert no_side_effects == []


def test_guard_checks_the_database_the_server_actually_connected_to(monkeypatch, test_db_url):
    """A URL that looks like a test database is still refused if the server reports another database."""
    commands = []
    monkeypatch.setattr(mu.subprocess, "run", lambda *a, **k: commands.append(a) or pytest.fail("migration command executed"))
    monkeypatch.setattr(mu, "_current_database", lambda url: "fovea")
    with pytest.raises(mu.UnsafeDatabaseError, match="connected to 'fovea'"):
        mu.round_trip(test_db_url, "e1b42fd0e2d7", None)
    assert commands == []


def test_guard_accepts_the_real_test_database(test_db_url):
    assert mu.assert_test_database(test_db_url) == "fovea_test"


def test_allowlist_is_exactly_fovea_test():
    assert mu.ALLOWED_TEST_DATABASES == frozenset({"fovea_test"})


# ---------------------------------------------------------- snapshot completeness

def _exec(url: str, *statements: str) -> None:
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as c:
            for s in statements:
                c.execute(text(s))
    finally:
        engine.dispose()


@pytest.fixture
def probe_url(test_db_url):
    """Test database URL; removes every probe object afterwards, even on failure."""
    cleanup = ("DROP TABLE IF EXISTS zz_probe CASCADE", "DROP FUNCTION IF EXISTS zz_probe_fn() CASCADE")
    _exec(test_db_url, *cleanup)
    yield test_db_url
    _exec(test_db_url, *cleanup)


def _changed(before: dict, after: dict, key: str, needle: str) -> list[str]:
    diffs = mu.diff_snapshots(before, after)
    hits = [d for d in diffs if d.startswith(key) and needle in d]
    assert hits, f"expected a {key} difference mentioning {needle!r}; got {diffs}"
    return hits


FN_V1 = "CREATE OR REPLACE FUNCTION zz_probe_fn() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$"
FN_V2 = "CREATE OR REPLACE FUNCTION zz_probe_fn() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'append-only'; END $$"


def test_extension_functions_are_not_captured(test_db_url):
    """pgvector installs many functions in `public`; they are extension-owned and must not appear."""
    assert mu.schema_snapshot(test_db_url)["__functions__"] == []


def test_function_definition_changes_are_detected(probe_url):
    base = mu.schema_snapshot(probe_url)
    _exec(probe_url, FN_V1)
    v1 = mu.schema_snapshot(probe_url)
    _changed(base, v1, "__functions__", "zz_probe_fn")
    _exec(probe_url, FN_V2)  # same signature, different body
    v2 = mu.schema_snapshot(probe_url)
    hits = _changed(v1, v2, "__functions__", "zz_probe_fn")
    assert any("append-only" in h for h in hits)


def test_partial_index_predicate_and_expression_changes_are_detected(probe_url):
    _exec(probe_url, "CREATE TABLE zz_probe (id int, name text)",
          "CREATE UNIQUE INDEX zz_probe_ix ON zz_probe (name) WHERE name <> ''")
    v1 = mu.schema_snapshot(probe_url)
    assert any("WHERE" in d for _, d in v1["zz_probe"]["indexes"])
    _exec(probe_url, "DROP INDEX zz_probe_ix", "CREATE UNIQUE INDEX zz_probe_ix ON zz_probe (name) WHERE name IS NOT NULL")
    v2 = mu.schema_snapshot(probe_url)
    _changed(v1, v2, "zz_probe.indexes", "IS NOT NULL")  # same name, columns and uniqueness: only the predicate differs
    _exec(probe_url, "DROP INDEX zz_probe_ix", "CREATE UNIQUE INDEX zz_probe_ix ON zz_probe (lower(name))")
    v3 = mu.schema_snapshot(probe_url)
    _exec(probe_url, "DROP INDEX zz_probe_ix", "CREATE UNIQUE INDEX zz_probe_ix ON zz_probe (upper(name))")
    v4 = mu.schema_snapshot(probe_url)
    _changed(v3, v4, "zz_probe.indexes", "upper(name)")  # expression index: only the expression differs


def test_trigger_behaviour_changes_are_detected(probe_url):
    _exec(probe_url, "CREATE TABLE zz_probe (id int)", FN_V1,
          "CREATE TRIGGER zz_probe_trg BEFORE INSERT ON zz_probe FOR EACH ROW EXECUTE FUNCTION zz_probe_fn()")
    v1 = mu.schema_snapshot(probe_url)
    # Events change, same name and timing.
    _exec(probe_url, "DROP TRIGGER zz_probe_trg ON zz_probe",
          "CREATE TRIGGER zz_probe_trg BEFORE UPDATE OR DELETE ON zz_probe FOR EACH ROW EXECUTE FUNCTION zz_probe_fn()")
    v2 = mu.schema_snapshot(probe_url)
    _changed(v1, v2, "__triggers__", "DELETE OR UPDATE")  # PostgreSQL normalises the event order
    # A WHEN condition is added.
    _exec(probe_url, "DROP TRIGGER zz_probe_trg ON zz_probe",
          "CREATE TRIGGER zz_probe_trg BEFORE UPDATE OR DELETE ON zz_probe FOR EACH ROW WHEN (OLD.id > 0) EXECUTE FUNCTION zz_probe_fn()")
    v3 = mu.schema_snapshot(probe_url)
    _changed(v2, v3, "__triggers__", "WHEN")
    # The trigger is disabled: the definition is unchanged, the enabled state goes from 'O' (origin/enabled) to 'D' (disabled).
    _exec(probe_url, "ALTER TABLE zz_probe DISABLE TRIGGER zz_probe_trg")
    v4 = mu.schema_snapshot(probe_url)
    (before,), (after,) = ([t for t in snap["__triggers__"] if t[1] == "zz_probe_trg"] for snap in (v3, v4))
    assert before[2] == after[2], "disabling must not change the trigger definition"
    assert (before[3], after[3]) == ("O", "D")
    hits = _changed(v3, v4, "__triggers__", "zz_probe_trg")
    assert any("removed" in h and h.endswith("'O')") for h in hits) and any("added" in h and h.endswith("'D')") for h in hits)
    # The trigger's function body changes: trigger definition identical, behaviour different.
    _exec(probe_url, FN_V2)
    v5 = mu.schema_snapshot(probe_url)
    assert v5["__triggers__"] == v4["__triggers__"]
    _changed(v4, v5, "__functions__", "append-only")


def test_identical_schemas_have_no_differences(test_db_url):
    assert mu.diff_snapshots(mu.schema_snapshot(test_db_url), mu.schema_snapshot(test_db_url)) == []
