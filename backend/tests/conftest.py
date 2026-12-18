import os
import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_test")
os.environ["DATABASE_URL"] = TEST_URL
os.environ["LLM_PROVIDER"] = "deterministic"
# Environment variables override backend/.env. Blank the keys so no test can ever reach a real
# model API or spend quota, even when a developer's .env contains a live key.
os.environ["GEMINI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
# Evaluation trials (app.eval.runner) reset and reseed their database on every trial.
# Point them at the test database so the test suite never touches fovea_eval or fovea.
# This must be set before app.eval.runner is imported (it reads the variable at import).
os.environ["EVAL_DATABASE_URL"] = TEST_URL

from app import db as dbmod  # noqa: E402
from app.seed import reset_and_seed  # noqa: E402
from migration_utils import alembic  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "eval_baseline: R2, deterministic evaluation compared with tests/fixtures/eval_baseline.json")
    config.addinivalue_line("markers", "migrations: R1, Alembic upgrade/downgrade round trips on the test database")


@pytest.fixture(scope="session")
def test_db_url() -> str:
    return TEST_URL


@pytest.fixture(scope="session", autouse=True)
def _migrate():
    alembic(TEST_URL, "upgrade", "head")
    dbmod.configure(TEST_URL)


@pytest.fixture
def db():
    s = dbmod.session()
    info = reset_and_seed(s)
    s.info["seed"] = info
    yield s
    s.close()


@pytest.fixture
def users(db):
    from app.models import User
    return {k: db.get(User, v) for k, v in db.info["seed"]["users"].items()}
