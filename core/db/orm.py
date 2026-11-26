from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Union


class SourceType(str, Enum):
    DEB = "deb"
    RPM = "rpm"
    PACMAN = "pacman"
    PYPI = "pypi"
    GITHUB = "github"
    LOCAL = "local"
    HOMEBREW = "homebrew"
    CHROMEBREW = "chromebrew"


class BuildSystem(str, Enum):
    MAKE = "make"
    CMAKE = "cmake"
    NINJA = "ninja"
    MESON = "meson"
    AUTOTOOLS = "autotools"
    SCONS = "scons"
    WAF = "waf"
    SETUPTOOLS = "setuptools"
    BREW = "brew"
    CREW = "crew"


@dataclass
class BasePackage:
    name: str
    version: str
    source: Union[str, SourceType]
    filepath: Optional[Path] = None
    build_system: Optional[Union[str, BuildSystem]] = None
    sha256: Optional[str] = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False, compare=False)

    def __post_init__(self):
        if not self.name or not isinstance(self.name, str):
            raise ValueError("Package name must be a non-empty string.")
        if not self.version or not isinstance(self.version, str):
            raise ValueError("Version must be a non-empty string.")
        if not isinstance(self.metadata, dict):
            raise TypeError("Metadata must be a dictionary.")
        if not isinstance(self.timestamp, datetime):
            raise TypeError("Timestamp must be a datetime object.")

        if isinstance(self.source, str):
            self.source = SourceType(self.source.lower())
        elif not isinstance(self.source, SourceType):
            raise TypeError("source must be a string or SourceType Enum.")

        if self.filepath is not None and not isinstance(self.filepath, Path):
            self.filepath = Path(self.filepath)

        if self.build_system is not None:
            if isinstance(self.build_system, str):
                self.build_system = BuildSystem(self.build_system.lower())
            elif not isinstance(self.build_system, BuildSystem):
                raise TypeError("build_system must be a string or BuildSystem Enum.")

    def set_metadata(self, key: str, value: Any) -> None:
        if not isinstance(key, str):
            raise TypeError("Metadata key must be a string.")
        with self._lock:
            self.metadata[key] = value

    def get_metadata(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self.metadata.get(key, default)

    def calculate_sha256(self, force: bool = False) -> str:
        with self._lock:
            if self.sha256 is not None and not force:
                return self.sha256
            if not self.filepath or not self.filepath.is_file():
                raise FileNotFoundError("Filepath is not set or file does not exist.")
            digest = hashlib.sha256()
            with open(self.filepath, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    digest.update(chunk)
            self.sha256 = digest.hexdigest()
            return self.sha256

    def to_dict(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "name": self.name,
                "version": self.version,
                "source": self.source.value if isinstance(self.source, Enum) else str(self.source),
                "filepath": str(self.filepath) if self.filepath else None,
                "build_system": (
                    self.build_system.value if isinstance(self.build_system, Enum) else self.build_system
                ),
                "sha256": self.sha256,
                "timestamp": self.timestamp.isoformat(),
                "metadata": dict(self.metadata),
            }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    def to_csv_dict(self, meta_prefix: str = "meta_") -> Dict[str, Any]:
        base = self.to_dict()
        meta = base.pop("metadata", {})
        row: Dict[str, Any] = {
            "name": base["name"],
            "version": base["version"],
            "source": base["source"],
            "build_system": base["build_system"] or "",
            "filepath": base["filepath"] or "",
            "sha256": base["sha256"] or "",
            "timestamp": base["timestamp"],
        }
        for key, value in meta.items():
            row[f"{meta_prefix}{key}"] = value
        return row

    @staticmethod
    def export_to_json(packages: List["BasePackage"], filepath: Path) -> None:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump([p.to_dict() for p in packages], f, indent=2, ensure_ascii=False)

    def __repr__(self) -> str:
        src = self.source.value if isinstance(self.source, Enum) else self.source
        return f"<BasePackage {self.name} v{self.version} ({src})>"
