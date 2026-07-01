"""
CORVUS File Operations — safe workspace file reading, writing, and searching.
Restricted to the configured workspace path for safety.
"""
import os
import re
from pathlib import Path
from typing import Optional

ALLOWED_EXTENSIONS = {
    ".html", ".htm", ".css", ".scss", ".sass", ".less",
    ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte",
    ".py", ".json", ".yaml", ".yml", ".toml", ".env",
    ".md", ".txt", ".xml", ".svg",
}

MAX_FILE_SIZE = 150_000   # bytes — skip files larger than this
MAX_FILES_TO_READ = 20    # max files sent to coder in one request


class FileOps:
    def __init__(self):
        self._workspace: Optional[Path] = None

    def set_workspace(self, path: str):
        p = Path(path).expanduser().resolve()
        if not p.exists():
            raise ValueError(f"Workspace path does not exist: {p}")
        self._workspace = p
        print(f"[CORVUS FileOps] Workspace set: {self._workspace}")

    @property
    def workspace(self) -> Optional[Path]:
        return self._workspace

    def _safe_path(self, file_path: str) -> Path:
        """Resolve path and verify it's inside the workspace."""
        p = Path(file_path).expanduser().resolve()
        if self._workspace and not str(p).startswith(str(self._workspace)):
            raise PermissionError(f"Path outside workspace: {p}")
        return p

    def list_files(self, max_depth: int = 6) -> list[str]:
        """List all editable files in workspace, sorted by relevance."""
        if not self._workspace:
            return []
        files = []
        try:
            for root, dirs, filenames in os.walk(self._workspace):
                # Skip common noise directories
                dirs[:] = [d for d in dirs if d not in {
                    "node_modules", ".git", "__pycache__", ".venv", "venv",
                    "dist", "build", ".next", ".nuxt", "coverage", ".pytest_cache",
                }]
                depth = len(Path(root).relative_to(self._workspace).parts)
                if depth > max_depth:
                    dirs.clear()
                    continue
                for f in filenames:
                    fp = Path(root) / f
                    if fp.suffix.lower() in ALLOWED_EXTENSIONS:
                        if fp.stat().st_size <= MAX_FILE_SIZE:
                            files.append(str(fp.relative_to(self._workspace)))
        except Exception as e:
            print(f"[CORVUS FileOps] List error: {e}")
        return sorted(files)

    def read_file(self, relative_path: str) -> Optional[str]:
        if not self._workspace:
            return None
        try:
            fp = self._safe_path(str(self._workspace / relative_path))
            return fp.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            print(f"[CORVUS FileOps] Read error {relative_path}: {e}")
            return None

    def write_file(self, relative_path: str, content: str) -> bool:
        if not self._workspace:
            return False
        try:
            fp = self._safe_path(str(self._workspace / relative_path))
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
            print(f"[CORVUS FileOps] Wrote: {relative_path}")
            return True
        except Exception as e:
            print(f"[CORVUS FileOps] Write error {relative_path}: {e}")
            return False

    def apply_change(self, relative_path: str, find: str, replace: str) -> tuple[bool, str]:
        """Apply a find-replace change to a file. Returns (success, diff_summary)."""
        content = self.read_file(relative_path)
        if content is None:
            return False, f"Could not read {relative_path}"
        if find not in content:
            # Try a looser match (strip whitespace differences)
            normalized = re.sub(r'\s+', ' ', content)
            normalized_find = re.sub(r'\s+', ' ', find)
            if normalized_find not in normalized:
                return False, f"Could not find the target text in {relative_path}"

        new_content = content.replace(find, replace, 1)
        if new_content == content:
            return False, "No change made — text already matches target"
        ok = self.write_file(relative_path, new_content)
        if ok:
            return True, f"Modified {relative_path}"
        return False, f"Failed to write {relative_path}"

    def create_file(self, relative_path: str, content: str) -> bool:
        return self.write_file(relative_path, content)

    def search_files(self, query: str, case_sensitive: bool = False) -> list[str]:
        """Return list of relative paths containing the query string."""
        if not self._workspace:
            return []
        results = []
        flags = 0 if case_sensitive else re.IGNORECASE
        pattern = re.compile(re.escape(query), flags)
        for rel in self.list_files():
            content = self.read_file(rel)
            if content and pattern.search(content):
                results.append(rel)
        return results[:MAX_FILES_TO_READ]

    def read_relevant_files(self, keywords: list[str], limit: int = 6) -> dict[str, str]:
        """Read files most likely relevant to the given keywords."""
        all_files = self.list_files()
        scores: dict[str, int] = {}

        kw_lower = [k.lower() for k in keywords]

        for rel in all_files:
            score = 0
            rel_lower = rel.lower()
            # Filename match
            for kw in kw_lower:
                if kw in rel_lower:
                    score += 10
            # Content match (read a sample)
            content = self.read_file(rel)
            if content:
                content_lower = content.lower()
                for kw in kw_lower:
                    score += content_lower.count(kw)
            if score > 0:
                scores[rel] = score

        top = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:limit]
        result = {}
        for rel, _ in top:
            content = self.read_file(rel)
            if content:
                result[rel] = content[:8000]  # cap per file
        return result

    def detect_project_type(self) -> str:
        """Guess the project type from files in the workspace."""
        if not self._workspace:
            return "unknown"
        files = self.list_files()
        joined = " ".join(files).lower()
        if "package.json" in joined:
            if "next.config" in joined:
                return "next.js"
            if "vite.config" in joined:
                return "vite/react"
            return "node/js"
        if "requirements.txt" in joined or "pyproject.toml" in joined:
            return "python"
        if any(".html" in f for f in files):
            return "html/css"
        return "unknown"


file_ops = FileOps()
