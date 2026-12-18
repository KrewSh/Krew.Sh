"""R1 migration tooling: run Alembic against a chosen database and compare
schema snapshots, so every revision can be checked for a clean
upgrade -> downgrade -> upgrade round trip.

Alembic is run as a subprocess (`python -m alembic`), exactly as the launchers
and Dockerfile run it. `alembic/env.py` picks the target database from
MIGRATE_DATABASE_URL.

Safety: destructive operations (any `downgrade`, and `round_trip`) refuse to run unless
`assert_test_database` confirms the target is a dedicated test database. The check
does not trust the caller: it parses the URL *and* asks the server which database the
connection actually reached."""

import os
import subprocess
import sys
from pathlib import Path
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parent.parent

# Exact allowlist of databases that destructive migration commands may touch. Any other name is
# refused, including names that merely end in "_test".
ALLOWED_TEST_DATABASES = frozenset({"fovea_test"})
# Connection parameters that could make libpq connect to a different database than the URL's path.
_REDIRECTING_QUERY_KEYS = {"dbname", "database", "service", "servicefile"}


class UnsafeDatabaseError(RuntimeError):
    """Raised before any destructive migration command when the target is not a test database."""


def _current_database(url: str) -> str:
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            return c.execute(text("SELECT current_database()")).scalar()
    finally:
        engine.dispose()


def assert_test_database(url: str) -> str:
    """Returns the database name if `url` is verifiably a dedicated test database; otherwise
    raises UnsafeDatabaseError. Checks, in order (the first three need no connection):
    PostgreSQL backend, a database name in ALLOWED_TEST_DATABASES, no query parameters that could
    redirect the connection, and `current_database()` on the server equal to that name."""
    try:
        u = make_url(url)
    except Exception as e:  # noqa: BLE001 - any unparsable URL is unsafe
        raise UnsafeDatabaseError(f"Refusing to migrate: cannot parse database URL ({e}).") from e
    if u.get_backend_name() != "postgresql":
        raise UnsafeDatabaseError(f"Refusing to migrate: {u.get_backend_name()!r} is not the PostgreSQL test database.")
    name = u.database or ""
    if name not in ALLOWED_TEST_DATABASES:
        raise UnsafeDatabaseError(f"Refusing to migrate database {name!r}: only {sorted(ALLOWED_TEST_DATABASES)} may be migrated destructively.")
    redirect = sorted(_REDIRECTING_QUERY_KEYS & set(u.query))
    if redirect:
        raise UnsafeDatabaseError(f"Refusing to migrate: URL query parameters {redirect} could redirect the connection away from {name!r}.")
    actual = _current_database(url)
    if actual != name:
        raise UnsafeDatabaseError(f"Refusing to migrate: URL names {name!r} but the server connected to {actual!r}.")
    return name


def alembic(url: str, *args: str) -> str:
    """Runs `python -m alembic <args>` against `url` and returns stdout.
    Any `downgrade` is refused unless the target is a verified test database."""
    if args and args[0] == "downgrade":
        assert_test_database(url)
    proc = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR, capture_output=True, text=True,
                          env={**os.environ, "MIGRATE_DATABASE_URL": url})
    if proc.returncode != 0:
        raise RuntimeError(f"alembic {' '.join(args)} failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout


def revisions() -> list[tuple[str, str | None]]:
    """(revision, down_revision) pairs from base to head. Fails on branches or merges,
    which the round-trip procedure does not support."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Expected exactly one Alembic head, found {heads}")
    out = []
    for rev in script.walk_revisions():  # head -> base
        if isinstance(rev.down_revision, tuple):
            raise RuntimeError(f"Merge revision {rev.revision} is not supported by the round-trip tooling")
        out.append((rev.revision, rev.down_revision))
    return list(reversed(out))


def current(url: str) -> str | None:
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            if not inspect(c).has_table("alembic_version"):
                return None
            return c.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()


# Full index definitions (CREATE INDEX ... including expressions, partial-index WHERE
# predicates, uniqueness, method and INCLUDE columns), grouped by table.
_INDEX_DEFS = text("SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1, 2")

# Complete source of user-defined functions and procedures in `public` (pg_get_functiondef),
# keyed by signature. Functions owned by an extension (e.g. pgvector's) are excluded: they
# are not managed by Alembic. Aggregates are excluded because pg_get_functiondef rejects them.
_FUNCTION_DEFS = text("""
    SELECT p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')' AS signature,
           pg_get_functiondef(p.oid) AS definition
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public'
      AND p.prokind IN ('f', 'p')
      AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e')
    ORDER BY 1
""")

# Complete trigger definitions (pg_get_triggerdef: timing, events, UPDATE OF columns, FOR EACH
# ROW/STATEMENT, WHEN condition, function and arguments) plus the enabled state. Internal
# triggers (those PostgreSQL creates for foreign keys) are excluded; FKs are compared separately.
# The behaviour of the trigger function itself is covered by `functions`.
_TRIGGER_DEFS = text("""
    SELECT c.relname AS table_name, t.tgname AS trigger_name, pg_get_triggerdef(t.oid) AS definition, t.tgenabled::text AS enabled
    FROM pg_trigger t
    JOIN pg_class c ON c.oid = t.tgrelid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND NOT t.tgisinternal
    ORDER BY 1, 2
""")


def schema_snapshot(url: str) -> dict:
    """A comparable description of the public schema: per table, the columns, primary key,
    foreign keys, full index definitions (with expressions and partial-index predicates), unique
    and check constraints; plus every user-defined function's full source (`__functions__`) and
    every trigger's full definition and enabled state (`__triggers__`). `alembic_version` is excluded."""
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            insp = inspect(c)
            index_defs: dict[str, list] = {}
            for table, name, definition in c.execute(_INDEX_DEFS):
                index_defs.setdefault(table, []).append((name, definition))
            snap: dict = {}
            for t in sorted(insp.get_table_names()):
                if t == "alembic_version":
                    continue
                snap[t] = {
                    "columns": [(col["name"], str(col["type"]), col["nullable"], str(col.get("default"))) for col in insp.get_columns(t)],
                    "pk": insp.get_pk_constraint(t).get("constrained_columns"),
                    "fks": sorted((tuple(fk["constrained_columns"]), fk["referred_table"], tuple(fk["referred_columns"]), str(fk.get("options"))) for fk in insp.get_foreign_keys(t)),
                    "indexes": sorted(index_defs.get(t, [])),
                    "uniques": sorted((u["name"], tuple(u["column_names"])) for u in insp.get_unique_constraints(t)),
                    "checks": sorted((ck["name"], ck["sqltext"]) for ck in insp.get_check_constraints(t)),
                }
            snap["__functions__"] = [tuple(r) for r in c.execute(_FUNCTION_DEFS)]
            snap["__triggers__"] = [tuple(r) for r in c.execute(_TRIGGER_DEFS)]
            return snap
    finally:
        engine.dispose()


def _diff_lists(label: str, before: list, after: list) -> list[str]:
    removed = [x for x in before if x not in after]
    added = [x for x in after if x not in before]
    out = [f"{label}: removed {x!r}" for x in removed] + [f"{label}: added {x!r}" for x in added]
    return out or [f"{label}: order changed before={before!r} after={after!r}"]


def diff_snapshots(a: dict, b: dict) -> list[str]:
    """Human-readable differences between two snapshots (empty when identical)."""
    out = []
    for key in sorted(set(a) | set(b)):
        if key not in a:
            out.append(f"{key}: only present after the round trip")
        elif key not in b:
            out.append(f"{key}: missing after the round trip")
        elif a[key] != b[key]:
            if isinstance(a[key], dict):
                for part in sorted(set(a[key]) | set(b[key])):
                    x, y = a[key].get(part), b[key].get(part)
                    if x != y:
                        out.extend(_diff_lists(f"{key}.{part}", x, y) if isinstance(x, list) and isinstance(y, list) else
                                   [f"{key}.{part}: before={x!r} after={y!r}"])
            else:
                out.extend(_diff_lists(key, a[key], b[key]))
    return out


def round_trip(url: str, revision: str, down_revision: str | None) -> list[str]:
    """Starting from head: downgrade to just below `revision`, upgrade back to head, and
    return the schema differences against the original head schema (empty = clean).
    This exercises the downgrade of `revision` and of every revision above it.
    Refuses (before running any Alembic command) unless `url` is a verified test database."""
    assert_test_database(url)
    alembic(url, "upgrade", "head")
    before = schema_snapshot(url)
    target = down_revision or "base"
    alembic(url, "downgrade", target)
    now = current(url)
    if now != down_revision:
        return [f"after downgrade to {target}, alembic_version is {now!r}"]
    alembic(url, "upgrade", "head")
    return diff_snapshots(before, schema_snapshot(url))
