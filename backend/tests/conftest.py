import os
import subprocess
import sys
import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_test")
os.environ["DATABASE_URL"] = TEST_URL
os.environ["LLM_PROVIDER"] = "deterministic"

from app import db as dbmod  # noqa: E402
from app.seed import reset_and_seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _migrate():
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, env={**os.environ, "MIGRATE_DATABASE_URL": TEST_URL}, cwd=os.path.dirname(os.path.dirname(__file__)))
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
