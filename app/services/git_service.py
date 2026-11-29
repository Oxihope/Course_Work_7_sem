from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class GitInfo:
    is_repo: bool
    commit: str | None = None
    branch: str | None = None
    changed_files: list[str] | None = None
    error: str | None = None


class GitService:
    """Read-only Git integration.

    The system never commits, pushes or creates pull requests. It only reads
    the current commit and the list of changed files for actualization.
    """

    def get_info(self, repo_path: str | Path, since_commit: str | None = None) -> GitInfo:
        path = Path(repo_path)
        inside = self._run(path, "rev-parse", "--is-inside-work-tree")
        if inside != "true":
            return GitInfo(is_repo=False, error="Directory is not a Git repository")

        commit = self._run(path, "rev-parse", "HEAD")
        if commit is None:
            return GitInfo(is_repo=False, error="Cannot read Git HEAD")
        branch = self._run(path, "rev-parse", "--abbrev-ref", "HEAD")

        changed_files: list[str] = []
        if since_commit:
            output = self._run(path, "diff", "--name-only", f"{since_commit}..HEAD")
            if output:
                changed_files = [line.strip() for line in output.splitlines() if line.strip()]

        return GitInfo(
            is_repo=True,
            commit=commit,
            branch=branch,
            changed_files=changed_files,
        )

    def get_head_commit(self, repo_path: str | Path) -> str | None:
        return self._run(Path(repo_path), "rev-parse", "HEAD")

    @staticmethod
    def _run(path: Path, *args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", "-C", str(path), *args],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            logger.warning("Git command failed: %s", exc)
            return None
        if result.returncode != 0:
            logger.warning("Git command returned %s: %s", result.returncode, result.stderr.strip())
            return None
        return result.stdout.strip()
