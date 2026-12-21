from pathlib import Path


class LocalFiles:
    """The project's files on disk. Every path stays inside the project root."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    @property
    def name(self) -> str:
        return self.root.name

    def _path(self, path: str) -> Path:
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise ValueError(f"{path} is outside the project")
        return full

    def read(self, path: str) -> str | None:
        full = self._path(path)
        return full.read_text(encoding="utf-8") if full.is_file() else None

    def write(self, path: str, text: str) -> None:
        full = self._path(path)
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8", newline="\n")

    def remove(self, path: str) -> None:
        self._path(path).unlink(missing_ok=True)

    def glob(self, pattern: str) -> list[str]:
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.glob(pattern) if p.is_file())
