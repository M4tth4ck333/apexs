from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import logging
from pathlib import Path
import shutil
import sys
import threading
from typing import Any, Dict, List, Optional, Union

import numpy as np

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
    MAGNET = "magnet"
    IPV8 = "ipv8"
    OCI = "oci"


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
    ALIEN = "alien"
    ZDLC = "zdlc"
    DOCKER = "docker"
    CUSTOM = "custom"


def _resolve_binary(name: str, fallbacks: Optional[List[str]] = None) -> str:
    found = shutil.which(name)
    if found:
        return found
    for candidate in fallbacks or []:
        if Path(candidate).is_file():
            return candidate
    raise FileNotFoundError(f"Command '{name}' not found in PATH or fallback locations.")


@dataclass
class AbstractAPEXSEntity(ABC):
    name: str
    gamma: float = 1.0
    marker: str = "Z;CCCCC0N*UTC"
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name or not isinstance(self.name, str):
            raise ValueError("Package name must be a non-empty string.")
        if self.gamma <= 0:
            raise ValueError("gamma must be > 0.")
        if not isinstance(self.metadata, dict):
            raise TypeError("metadata must be a dict.")
        if not isinstance(self.timestamp, datetime):
            raise TypeError("timestamp must be a datetime object.")

    @abstractmethod
    def compute_hash(self) -> str:
        """Berechnet den kanonischen Hash der Entität."""

    @abstractmethod
    def to_vector(self, dims: int = 8) -> np.ndarray:
        """Liefert den gamma-skalierten NumPy-Signaturvektor."""

    def sha256_payload(self, payload: Any) -> str:
        raw = json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def apply_gamma(self, vec: np.ndarray) -> np.ndarray:
        arr = np.asarray(vec, dtype=np.float64)
        return np.sign(arr) * (np.abs(arr) ** self.gamma)

    def to_manifest(self, dims: int = 8) -> Dict[str, Any]:
        return {
            "kind": self.__class__.__name__,
            "name": self.name,
            "marker": self.marker,
            "gamma": float(self.gamma),
            "timestamp": self.timestamp.isoformat(),
            "hash": self.compute_hash(),
            "vector": self.to_vector(dims=dims).tolist(),
            "metadata": dict(self.metadata),
        }


@dataclass
class GammaDOM3D:
    coords: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=np.float64))
    gamma: float = 1.0
    marker: str = "Z;CCCCC0N*UTC"
    dom_hash: Optional[str] = None
    spectral_vector: Optional[np.ndarray] = None

    def __post_init__(self) -> None:
        arr = np.asarray(self.coords, dtype=np.float64)
        if arr.shape != (3,):
            raise ValueError(f"coords must have shape (3,), got {arr.shape}")
        self.coords = arr
        if self.gamma <= 0:
            raise ValueError("gamma must be > 0")
        if self.spectral_vector is not None:
            self.spectral_vector = np.asarray(self.spectral_vector, dtype=np.float64)

    def gamma_scaled_coords(self) -> np.ndarray:
        return np.sign(self.coords) * (np.abs(self.coords) ** self.gamma)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "coords": self.coords.tolist(),
            "coords_gamma": self.gamma_scaled_coords().tolist(),
            "gamma": float(self.gamma),
            "marker": self.marker,
            "dom_hash": self.dom_hash,
            "spectral_vector": self.spectral_vector.tolist() if self.spectral_vector is not None else None,
        }


@dataclass
class BasePackage(AbstractAPEXSEntity):
    version: str = "0.1.0"
    source: Union[str, SourceType] = SourceType.LOCAL
    filepath: Optional[Path] = None
    build_system: Optional[Union[str, BuildSystem]] = None
    sha256: Optional[str] = None
    dom_3d: Optional[GammaDOM3D] = None
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        self._validate_fields()
        self._convert_enums()

    def _validate_fields(self) -> None:
        if not self.version or not isinstance(self.version, str):
            raise ValueError("Version must be a non-empty string.")
        if self.filepath is not None and not isinstance(self.filepath, Path):
            self.filepath = Path(self.filepath)
        if self.dom_3d is not None and not isinstance(self.dom_3d, GammaDOM3D):
            raise TypeError("dom_3d must be a GammaDOM3D instance.")

    def _convert_enums(self) -> None:
        if isinstance(self.source, str):
            try:
                self.source = SourceType(self.source.lower())
            except ValueError as exc:
                raise ValueError(
                    f"Invalid source type '{self.source}'. Allowed: {[s.value for s in SourceType]}"
                ) from exc
        elif not isinstance(self.source, SourceType):
            raise TypeError("source must be a string or SourceType Enum.")

        if self.build_system is not None:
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
        with self._lock:
            self.metadata[key] = value
        logging.debug(f"Metadata '{key}' set for package '{self.name}'.")

    def get_metadata(self, key: str, default: Any = None) -> Any:
        with self._lock:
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
            digest = h.hexdigest()
            with self._lock:
                self.sha256 = digest
            logging.info(f"SHA256 calculated for '{self.name}': {digest}")
            return digest
        except Exception as e:
            logging.error(f"Error calculating SHA256 for '{self.name}': {e}")
            return None

    def compute_hash(self) -> str:
        with self._lock:
            return self.sha256_payload(
                {
                    "name": self.name,
                    "version": self.version,
                    "source": self.source.value,
                    "build_system": self.build_system.value if self.build_system else None,
                    "sha256": self.sha256,
                    "dom_hash": self.dom_3d.dom_hash if self.dom_3d else None,
                    "marker": self.marker,
                }
            )

    def to_vector(self, dims: int = 8) -> np.ndarray:
        with self._lock:
            if self.dom_3d and self.dom_3d.spectral_vector is not None:
                base = np.asarray(self.dom_3d.spectral_vector, dtype=np.float64).ravel()
            elif self.dom_3d:
                base = self.dom_3d.gamma_scaled_coords()
            else:
                base = np.ones(3, dtype=np.float64)
            vec = np.zeros(dims, dtype=np.float64)
            n = min(dims, base.size)
            vec[:n] = base[:n]
            return self.apply_gamma(vec)

    def to_json_dict(self) -> Dict[str, Any]:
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
                "marker": self.marker,
                "gamma": float(self.gamma),
                "timestamp": self.timestamp.isoformat(),
                "dom_3d": self.dom_3d.to_dict() if self.dom_3d else None,
                "metadata": dict(self.metadata),
            }

    def to_json(self) -> str:
        return json.dumps(self.to_json_dict(), indent=2, ensure_ascii=False)

    def to_csv_dict(self, meta_prefix: str = "meta_") -> Dict[str, Any]:
        d = self.to_json_dict()
        d["filepath"] = d["filepath"] or ""
        d["build_system"] = d["build_system"] or ""
        d["sha256"] = d["sha256"] or ""
        meta = d.pop("metadata", {})
        d.pop("dom_3d", None)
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
            msg = f"No specific async build method found for '{self.build_system.value}'."
            logging.warning(msg)
            raise NotImplementedError(msg)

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
async def _run_subprocess(
        self, args: List[str], cwd: Optional[Path] = None, timeout: float = 120.0
    ) -> str:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(cwd) if cwd else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.communicate()
            raise RuntimeError(f"Command timed out ({timeout}s): {' '.join(args)}") from exc
        out_str = stdout.decode(errors="replace").strip()
        err_str = stderr.decode(errors="replace").strip()
        if proc.returncode != 0:
            raise RuntimeError(f"Command failed ({' '.join(args)}): {err_str}")
        return out_str

    async def _build_alien(self) -> None:
        alien_bin = _resolve_binary("alien")
        if not self.filepath or not self.filepath.is_file():
            raise FileNotFoundError(f"Alien requires a package file for '{self.name}'.")
        target_flag = self.get_metadata("alien_target") or "--to-tgz"
        out = await self._run_subprocess([alien_bin, target_flag, str(self.filepath)])
        logging.info(f"Alien conversion for '{self.name}' successful:\n{out}")
