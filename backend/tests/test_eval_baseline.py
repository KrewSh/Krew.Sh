"""R2: evaluation baseline.

Runs every scenario x condition once with the deterministic test provider (not an LLM),
using the existing `app.eval.runner.run_trial`, and compares the stable fields of each
result with tests/fixtures/eval_baseline.json, captured before M1.

Nothing is written to the main database: `run_batch` is not used, so no
EvaluationResult rows are stored. Trials reset and reseed the test database
(conftest points EVAL_DATABASE_URL at it).

To regenerate the fixture after an *intended* change, give a written reason:

    FOVEA_UPDATE_EVAL_BASELINE="<reason>" python -m pytest tests/test_eval_baseline.py

Regeneration runs every trial twice and refuses to write if the two runs differ, appends
the reason to the fixture's history, and then skips the test so the new fixture is reviewed
(and committed with the reason) rather than passing silently."""

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
import pytest
from app.eval.runner import run_trial
from app.eval.scenarios import SCENARIOS

pytestmark = pytest.mark.eval_baseline

FIXTURE = Path(__file__).parent / "fixtures" / "eval_baseline.json"
CONDITIONS = ["B0", "C0", "C1", "C2", "C3"]
PROVIDER = "deterministic"
# Stable fields only. latency_ms is timing-dependent and cost is always 0 for this provider.
FIELDS = ("outcome", "success", "violations", "duplicates", "failure_category")


def run_all() -> dict:
    results: dict = {}
    for sc in SCENARIOS:
        for cond in CONDITIONS:
            r = run_trial(sc, cond, PROVIDER)
            results.setdefault(sc.id, {})[cond] = {"skipped": True} if r.get("skipped") else {k: r[k] for k in FIELDS}
    return results


def diff(expected: dict, actual: dict) -> list[str]:
    out = []
    for sid in sorted(set(expected) | set(actual)):
        for cond in sorted(set(expected.get(sid, {})) | set(actual.get(sid, {}))):
            e, a = expected.get(sid, {}).get(cond), actual.get(sid, {}).get(cond)
            if e != a:
                out.append(f"{sid} / {cond}:\n    expected {e}\n    actual   {a}")
    return out


# Code that determines evaluation results. A dirty path here means the baseline was not captured
# from committed application code.
BACKEND_DIR = Path(__file__).resolve().parent.parent
RESULT_CODE_PATHS = (BACKEND_DIR / "app", BACKEND_DIR / "alembic")
PROVENANCE_KEYS = ("captured_at", "git_commit", "reason", "working_tree_dirty", "app_code_dirty", "dirty_paths")


REPO_DIR = Path(__file__).parent  # any directory inside the repository; git finds the root


def _git(*args: str, cwd: Path = REPO_DIR) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True, cwd=cwd).stdout


def _git_commit(cwd: Path = REPO_DIR) -> str | None:
    try:
        return _git("rev-parse", "--short", "HEAD", cwd=cwd).strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def working_tree_state(cwd: Path = REPO_DIR, code_paths=RESULT_CODE_PATHS) -> dict:
    """Whether the working tree was clean when a baseline was captured. `working_tree_dirty` covers
    the whole repository (tracked changes and untracked files); `app_code_dirty` only `code_paths`,
    the code that determines evaluation results. Values are None when git is unavailable.
    The parameters exist so tests can point it at an isolated repository."""
    try:
        dirty = [line for line in _git("status", "--porcelain=v1", "--untracked-files=all", cwd=cwd).splitlines() if line.strip()]
        app = [line for line in _git("status", "--porcelain=v1", "--untracked-files=all", "--", *map(str, code_paths), cwd=cwd).splitlines() if line.strip()]
    except (OSError, subprocess.CalledProcessError):
        return {"working_tree_dirty": None, "app_code_dirty": None, "dirty_paths": None}
    return {"working_tree_dirty": bool(dirty), "app_code_dirty": bool(app), "dirty_paths": dirty[:100]}


def _write_fixture(results: dict, reason: str, tree: dict, path: Path = FIXTURE, cwd: Path = REPO_DIR) -> None:
    """Appends a provenance entry to the history and writes the fixture to `path`
    (the real baseline by default; tests pass a temporary path)."""
    history = []
    if path.exists():
        history = json.loads(path.read_text(encoding="utf-8")).get("history", [])
    history.append({"captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_commit": _git_commit(cwd), "reason": reason, **tree})
    doc = {
        "schema": 1,
        "description": "R2 evaluation baseline: one trial per scenario x condition with the deterministic test provider "
                       "(not an LLM). Compared by tests/test_eval_baseline.py. Update only for intended changes, with a reason.",
        "provider": PROVIDER,
        "conditions": CONDITIONS,
        "fields": list(FIELDS),
        "history": history,
        "results": results,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, sort_keys=False, ensure_ascii=False) + "\n", encoding="utf-8")


def test_evaluation_matches_baseline():
    reason = os.environ.get("FOVEA_UPDATE_EVAL_BASELINE", "").strip()
    if reason:
        tree = working_tree_state()  # recorded before the trials run, i.e. for the code that produced them
        first, second = run_all(), run_all()
        unstable = diff(first, second)
        assert not unstable, "Evaluation is not deterministic; refusing to write a baseline:\n" + "\n".join(unstable)
        _write_fixture(first, reason, tree)
        pytest.skip(f"Baseline written to {FIXTURE.name}; review the diff and commit it with the reason.")

    assert FIXTURE.exists(), f"{FIXTURE} is missing. Capture it with FOVEA_UPDATE_EVAL_BASELINE=\"<reason>\"."
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert expected["provider"] == PROVIDER and expected["conditions"] == CONDITIONS and tuple(expected["fields"]) == FIELDS, \
        "Fixture was captured with different settings; regenerate it with a reason."
    changes = diff(expected["results"], run_all())
    assert not changes, ("Evaluation results differ from the baseline. If the change is intended, regenerate the "
                         "fixture with a written reason; otherwise this is a regression:\n" + "\n".join(changes))


def test_fixture_history_records_provenance():
    """Every capture records its commit, reason and whether the working tree was clean."""
    history = json.loads(FIXTURE.read_text(encoding="utf-8"))["history"]
    assert history, "fixture has no capture history"
    for entry in history:
        missing = [k for k in PROVENANCE_KEYS if k not in entry]
        assert not missing, f"history entry {entry.get('captured_at')} lacks {missing}"
        assert entry["reason"].strip()


def test_working_tree_state_classifies_dirty_paths(monkeypatch):
    outputs = {}

    def fake_git(*args, cwd=None):
        return outputs["app"] if "--" in args else outputs["all"]
    monkeypatch.setitem(globals(), "_git", fake_git)  # working_tree_state looks _git up in this module's globals

    outputs.update(all="", app="")
    assert working_tree_state() == {"working_tree_dirty": False, "app_code_dirty": False, "dirty_paths": []}
    outputs.update(all=" M docs/README.md\n?? backend/tests/new_test.py\n", app="")
    assert working_tree_state() == {"working_tree_dirty": True, "app_code_dirty": False, "dirty_paths": [" M docs/README.md", "?? backend/tests/new_test.py"]}
    outputs.update(all=" M backend/app/core/controller.py\n", app=" M backend/app/core/controller.py\n")
    state = working_tree_state()
    assert state["working_tree_dirty"] is True and state["app_code_dirty"] is True


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_real_git_provenance_in_isolated_repository(tmp_path):
    """Runs the real git-based capture against a throwaway repository and a temporary fixture file.
    The real baseline fixture is never written."""
    real_fixture_before = FIXTURE.read_bytes()

    repo = tmp_path / "repo"
    repo.mkdir()
    no_hooks = tmp_path / "no-hooks"
    no_hooks.mkdir()
    # Settings scoped to this throwaway repository only, so user/global git config cannot interfere.
    local = ["-c", "user.name=Fovea Test", "-c", "user.email=fovea-test@example.invalid", "-c", "commit.gpgsign=false",
             "-c", f"core.hooksPath={no_hooks}", "-c", "core.autocrlf=false"]

    def git(*args: str) -> str:
        return subprocess.run(["git", *local, *args], cwd=repo, capture_output=True, text=True, check=True).stdout

    def write(rel: str, content: str) -> None:
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    git("init", "-q")
    for rel in ("backend/app/core.py", "backend/alembic/env.py", "backend/tests/test_x.py", "docs/notes.md"):
        write(rel, f"# {rel}\n")
    git("add", "-A")
    git("commit", "-q", "-m", "initial")
    code_paths = (repo / "backend" / "app", repo / "backend" / "alembic")

    def state():
        return working_tree_state(repo, code_paths)

    # Clean tree.
    assert state() == {"working_tree_dirty": False, "app_code_dirty": False, "dirty_paths": []}
    # Docs modified: dirty, but application code clean.
    write("docs/notes.md", "changed\n")
    assert state() == {"working_tree_dirty": True, "app_code_dirty": False, "dirty_paths": [" M docs/notes.md"]}
    # Untracked test file: still not application code.
    write("backend/tests/new_test.py", "x = 1\n")
    s = state()
    assert s["app_code_dirty"] is False and "?? backend/tests/new_test.py" in s["dirty_paths"]
    # Staged change is also dirty.
    git("add", "docs/notes.md")
    assert "M  docs/notes.md" in state()["dirty_paths"]
    # Modified application code.
    write("backend/app/core.py", "changed\n")
    s = state()
    assert s["app_code_dirty"] is True and " M backend/app/core.py" in s["dirty_paths"]
    # Reverted, then an untracked migration file: application code dirty again.
    git("checkout", "--", "backend/app/core.py")
    assert state()["app_code_dirty"] is False
    write("backend/alembic/versions/0002_new.py", "revision = '0002'\n")
    s = state()
    assert s["app_code_dirty"] is True and "?? backend/alembic/versions/0002_new.py" in s["dirty_paths"]

    # Write two captures to a temporary fixture and check the recorded provenance.
    tmp_fixture = tmp_path / "fixtures" / "eval_baseline.json"
    head = git("rev-parse", "--short", "HEAD").strip()
    _write_fixture({"sample": {"C0": {"outcome": "succeeded"}}}, "isolated provenance test", s, path=tmp_fixture, cwd=repo)
    _write_fixture({"sample": {"C0": {"outcome": "succeeded"}}}, "second capture", state(), path=tmp_fixture, cwd=repo)
    doc = json.loads(tmp_fixture.read_text(encoding="utf-8"))
    assert [h["reason"] for h in doc["history"]] == ["isolated provenance test", "second capture"]
    for entry in doc["history"]:
        assert not [k for k in PROVENANCE_KEYS if k not in entry]
        assert entry["git_commit"] == head
        assert entry["working_tree_dirty"] is True and entry["app_code_dirty"] is True
    assert doc["results"] == {"sample": {"C0": {"outcome": "succeeded"}}}

    assert FIXTURE.read_bytes() == real_fixture_before, "the real baseline fixture must not be modified"


def test_working_tree_state_without_git(monkeypatch):
    def broken(*args, cwd=None):
        raise OSError("git not installed")
    monkeypatch.setitem(globals(), "_git", broken)
    assert working_tree_state() == {"working_tree_dirty": None, "app_code_dirty": None, "dirty_paths": None}
