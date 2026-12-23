from pathlib import Path, PureWindowsPath
from threading import Lock

from langchain_core.tools import tool


class ProjectPathError(ValueError):
    """A path violates the project directory guardrail."""


class ProjectFiles:
    """File operations scoped to one generation's project directory."""

    def __init__(self, project_root: Path):
        self.root = project_root.resolve()
        self.written_paths: list[Path] = []
        self._file_lock = Lock()

    def safe_path_for_project(self, path: str) -> Path:
        relative = PureWindowsPath(path)
        if relative.anchor or ".." in relative.parts or any(
            ":" in part or part.endswith((".", " ")) or PureWindowsPath(part).is_reserved()
            for part in relative.parts
        ):
            raise ProjectPathError("Use a relative path within the project directory.")
        resolved = self.root.joinpath(*relative.parts).resolve()
        if not resolved.is_relative_to(self.root):
            raise ProjectPathError("Path is outside the project directory.")
        return resolved

    def write_files(self, path: str, content: str) -> str:
        """Write complete UTF-8 file content at a relative project path."""
        target = self.safe_path_for_project(path)
        if target == self.root:
            raise ProjectPathError("A file path is required.")
        with self._file_lock:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
            self.written_paths.append(target)
        return f"WROTE: {target.relative_to(self.root).as_posix()}"

    def read_file(self, path: str) -> str:
        """Read a UTF-8 project file, returning empty text if it does not exist."""
        target = self.safe_path_for_project(path)
        with self._file_lock:
            return target.read_text(encoding="utf-8") if target.exists() else ""

    def file_paths(self, directory: str = ".") -> list[str]:
        target = self.safe_path_for_project(directory)
        if not target.is_dir():
            raise ValueError("Project directory does not exist.")
        files = []
        for entry in target.rglob("*"):
            relative = entry.relative_to(self.root).as_posix()
            safe_entry = self.safe_path_for_project(relative)
            if safe_entry.is_file():
                files.append(relative)
        return sorted(files)

    def list_files(self, directory: str = ".") -> str:
        """List files under a relative project directory."""
        return "\n".join(self.file_paths(directory)) or "No files found"

    def get_current_directory(self) -> str:
        """Return the current directory relative to the project root."""
        return "."

    def agent_tools(self):
        return [tool(method) for method in (
            self.read_file, self.write_files, self.list_files, self.get_current_directory
        )]
