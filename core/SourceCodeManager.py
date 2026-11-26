import asyncio
import csv
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import logging
from pathlib import Path
import shutil
import sys
from typing import Any, Dict, List, Optional, Union

LOG_FILE = "package_manager.log"
DEFAULT_LOG_LEVEL = logging.INFO


class SourceType(str, Enum):
    DEB = "deb"
    RPM = "rpm"
    PACMAN = "pacman"
    PYPI = "pypi"
    GITHUB = "github"
    LOCAL = "local"
    GIT = "git"
    HTTP = "http"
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
    POETRY = "poetry"
    PIP = "pip"
    GO = "go"
    CARGO = "cargo"
    BREW = "brew"
    CREW = "crew"


def _resolve_binary(name: str, fallbacks: Optional[List[str]] = None) -> str:
    found = shutil.which(name)
    if found:
        return found
    for candidate in fallbacks or []:
        if Path(candidate).is_file():
            return candidate
    raise FileNotFoundError(f"Command '{name}' not found in PATH or fallback locations.")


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

    def __post_init__(self):
        self._validate_fields()
        self._convert_enums()

    def _validate_fields(self):
        if not self.name or not isinstance(self.name, str):
            raise ValueError("Package name must be a non-empty string.")
        if not self.version or not isinstance(self.version, str):
            raise ValueError("Version must be a non-empty string.")
        if not isinstance(self.metadata, dict):
            raise TypeError("metadata must be a dict.")
        if not isinstance(self.timestamp, datetime):
            raise TypeError("timestamp must be a datetime object.")
        if self.filepath is not None and not isinstance(self.filepath, Path):
            self.filepath = Path(self.filepath)

    def _convert_enums(self):
        if isinstance(self.source, str):
            try:
                self.source = SourceType(self.source.lower())
            except ValueError as exc:
                raise ValueError(
                    f"Invalid source type '{self.source}'. Allowed: {[s.value for s in SourceType]}"
                ) from exc
        elif not isinstance(self.source, SourceType):
            raise TypeError("source must be a string or SourceType Enum.")

        if self.build_system:
            if isinstance(self.build_system, str):
                try:
                    self.build_system = BuildSystem(self.build_system.lower())
                except ValueError as exc:
                    raise ValueError(
                        f"Unsupported build system '{self.build_system}'. Allowed: {[b.value for b in BuildSystem]}"
                    ) from exc
            elif not isinstance(self.build_system, BuildSystem):
                raise TypeError("build_system must be a string or BuildSystem Enum.")

    def _source_dir(self) -> Path:
        if self.filepath is None:
            raise RuntimeError(f"No filepath configured for package '{self.name}'.")
        if self.filepath.is_dir():
            return self.filepath
        if self.filepath.is_file():
            return self.filepath.parent
        raise FileNotFoundError(f"Path does not exist for package '{self.name}': {self.filepath}")

    def set_metadata(self, key: str, value: Any) -> None:
        if not isinstance(key, str):
            raise TypeError("Metadata key must be a string.")
        self.metadata[key] = value
        logging.debug(f"Metadata '{key}' set for package '{self.name}'.")

    def get_metadata(self, key: str, default: Any = None) -> Any:
        return self.metadata.get(key, default)

    async def calculate_sha256(self, force: bool = False) -> Optional[str]:
        if self.sha256 is not None and not force:
            logging.debug(f"Using cached SHA256 for '{self.name}'.")
            return self.sha256
        if not self.filepath or not self.filepath.is_file():
            logging.warning(
                f"Cannot calculate SHA256 for '{self.name}': filepath is not a valid file."
            )
            return None

        h = hashlib.sha256()
        try:
            with open(self.filepath, "rb") as f:
                while chunk := await asyncio.to_thread(f.read, 65536):
                    h.update(chunk)
            self.sha256 = h.hexdigest()
            logging.info(f"SHA256 calculated for '{self.name}': {self.sha256}")
            return self.sha256
        except Exception as e:
            logging.error(f"Error calculating SHA256 for '{self.name}': {e}")
            return None

    def to_json_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["filepath"] = str(self.filepath) if self.filepath else None
        d["timestamp"] = self.timestamp.isoformat()
        if isinstance(d["source"], Enum):
            d["source"] = d["source"].value
        if isinstance(d["build_system"], Enum):
            d["build_system"] = d["build_system"].value
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_json_dict(), indent=2, ensure_ascii=False)

    def to_csv_dict(self, meta_prefix: str = "meta_") -> Dict[str, Any]:
        d = self.to_json_dict()
        d["filepath"] = d["filepath"] or ""
        d["build_system"] = d["build_system"] or ""
        d["sha256"] = d["sha256"] or ""
        meta = d.pop("metadata", {})
        for k, v in meta.items():
            d[f"{meta_prefix}{k}"] = v
        return d

    @staticmethod
    def _export_to_file(
        packages: List["BasePackage"], filepath: Path, exporter_func, mode: str, **kwargs
    ) -> None:
        if not packages:
            logging.warning(f"No packages to export to {filepath}.")
            return
        try:
            with open(filepath, mode, encoding="utf-8", **kwargs) as f:
                exporter_func(packages, f)
            logging.info(f"Packages successfully exported to {filepath}.")
        except Exception as e:
            logging.error(f"Failed to export packages to {filepath}: {e}")
            raise RuntimeError(f"Export failed: {e}")

    @staticmethod
    def export_to_csv(packages: List["BasePackage"], filepath: Path) -> None:
        def _write_csv(pkgs: List["BasePackage"], f):
            keys = set()
            rows = [p.to_csv_dict() for p in pkgs]
            for row in rows:
                keys.update(row.keys())
            ordered_keys = [
                "name", "version", "source", "build_system", "filepath", "sha256", "timestamp"
            ]
            remaining_keys = sorted([k for k in keys if k not in ordered_keys])
            writer = csv.DictWriter(f, fieldnames=ordered_keys + remaining_keys)
            writer.writeheader()
            writer.writerows(rows)

        BasePackage._export_to_file(packages, filepath, _write_csv, "w", newline="")

    @staticmethod
    def export_to_json(packages: List["BasePackage"], filepath: Path) -> None:
        def _write_json(pkgs: List["BasePackage"], f):
            json.dump([p.to_json_dict() for p in pkgs], f, indent=2, ensure_ascii=False)

        BasePackage._export_to_file(packages, filepath, _write_json, "w")

    async def _run_subprocess(self, args: List[str], cwd: Optional[Path] = None) -> str:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(cwd) if cwd else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        out_str = stdout.decode(errors="replace").strip()
        err_str = stderr.decode(errors="replace").strip()
        if proc.returncode != 0:
            logging.error(
                f"Command failed for '{self.name}' ({' '.join(args)}, rc={proc.returncode}): {err_str}"
            )
            raise RuntimeError(f"Command failed ({' '.join(args)}): {err_str}")
        return out_str

    async def build(self) -> None:
        if not self.build_system:
            logging.error(f"Cannot build package '{self.name}': No build system defined.")
            raise RuntimeError("No build system defined.")

        method_name = f"_build_{self.build_system.value.replace('-', '_')}"
        build_func = getattr(self, method_name, None)
        if build_func and asyncio.iscoroutinefunction(build_func):
            await build_func()
        else:
            logging.warning(
                f"No specific async build method found for '{self.build_system.value}'."
            )

    async def _build_make(self):
        src_dir = self._source_dir()
        out = await self._run_subprocess(["make", "-C", str(src_dir)])
        logging.info(f"Make build for '{self.name}' successful:\n{out}")

    async def _build_cmake(self):
        src_dir = self._source_dir()
        build_dir = src_dir / "build"
        build_dir.mkdir(parents=True, exist_ok=True)
        await self._run_subprocess(["cmake", str(src_dir), "-B", str(build_dir)])
        out = await self._run_subprocess(["cmake", "--build", str(build_dir)])
        logging.info(f"CMake build for '{self.name}' successful:\n{out}")

    async def _build_brew(self):
        brew_bin = _resolve_binary(
            "brew",
            [
                "/opt/homebrew/bin/brew",
                "/usr/local/bin/brew",
                "/home/linuxbrew/.linuxbrew/bin/brew",
            ],
        )
        target = (
            str(self.filepath)
            if (self.filepath and self.filepath.is_file())
            else (self.get_metadata("formula") or self.name)
        )
        cmd = [brew_bin, "install"]
        if self.get_metadata("cask"):
            cmd.append("--cask")
        cmd.append(target)
        out = await self._run_subprocess(cmd)
        logging.info(f"Homebrew build/install for '{self.name}' successful:\n{out}")

    async def _build_crew(self):
        crew_bin = _resolve_binary("crew", ["/usr/local/bin/crew"])
        target = self.get_metadata("crew_package") or self.name
        out = await self._run_subprocess([crew_bin, "install", target])
        logging.info(f"Chromebrew install for '{self.name}' successful:\n{out}")

    def __repr__(self) -> str:
        src = self.source.value if isinstance(self.source, Enum) else self.source
        return f"<BasePackage {self.name} v{self.version} ({src})>"


def setup_system_logging(log_level=DEFAULT_LOG_LEVEL):
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    logging.getLogger(__name__).info("System logging initialized.")
