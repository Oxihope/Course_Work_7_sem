from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from app.services.git_service import GitService


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_git_service_reads_commit_and_changed_files(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "docforge@example.com")
    _git(repo, "config", "user.name", "DocForge")
    (repo / "main.py").write_text("print('hello')\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial")

    service = GitService()
    first = service.get_info(repo)
    assert first.is_repo is True
    assert first.commit

    (repo / "main.py").write_text("print('hello world')\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "update")

    second = service.get_info(repo, since_commit=first.commit)
    assert second.commit != first.commit
    assert "main.py" in (second.changed_files or [])


def test_git_service_handles_non_repo(tmp_path: Path) -> None:
    info = GitService().get_info(tmp_path)
    assert info.is_repo is False
    assert info.error
