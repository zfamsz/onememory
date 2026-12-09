"""File tools for OneMemory, scoped to one project directory.

Every path is resolved against the project root and rejected when it
would escape it. Nothing outside the project directory can be read,
written or executed by these tools.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


class ToolError(RuntimeError):
    """A file-tool failure (including a path that escapes the project)."""


class ProjectTools:
    """Read/write/list files and run pytest inside a project directory."""

    def __init__(self, project_dir):
        self.root = Path(project_dir).resolve()

    def _resolve(self, rel_path):
        candidate = (self.root / rel_path).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ToolError(f"refusing path outside the project directory: {rel_path!r}")
        return candidate

    def read_file(self, rel_path):
        path = self._resolve(rel_path)
        if not path.is_file():
            raise ToolError(f"no such file in the project: {rel_path!r}")
        return path.read_text(encoding="utf-8")

    def write_file(self, rel_path, content):
        path = self._resolve(rel_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return str(path.relative_to(self.root))

    def list_files(self):
        """All files under the project root, as POSIX relative paths."""
        found = []
        for path in sorted(self.root.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                found.append(path.relative_to(self.root).as_posix())
        return found

    def run_pytest(self, args=None):
        """Run ``python -m pytest`` in the project directory.

        Returns ``{"returncode": int, "stdout": str, "stderr": str,
        "passed": bool}``. ``passed`` is True only when pytest exits 0.
        """
        cmd = [sys.executable, "-m", "pytest"] + list(args or ["-q"])
        proc = subprocess.run(cmd, cwd=self.root, capture_output=True,
                              text=True, timeout=300)
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "passed": proc.returncode == 0,
        }
