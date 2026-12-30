from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Union

import numpy as np


@dataclass
class AbstractAPEXSEntity(ABC):
    name: str
    gamma: float = 1.0
    marker: str = "Z;CCCCC0N*UTC"
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name or not isinstance(self.name, str):
            raise ValueError("name must be a non-empty string.")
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
class ABCNotationEntity(AbstractAPEXSEntity):
    abc_source: str = ""
    order_sensitive: bool = True

    def compute_hash(self) -> str:
        lines = [
            line.strip()
            for line in self.abc_source.splitlines()
            if line.strip() and not line.strip().startswith("%")
        ]
        if not self.order_sensitive:
            lines.sort()
        return self.sha256_payload(
            {
                "name": self.name,
                "marker": self.marker,
                "order_sensitive": self.order_sensitive,
                "lines": lines,
            }
        )

    def to_vector(self, dims: int = 8) -> np.ndarray:
        vec = np.zeros(dims, dtype=np.float64)
        for idx, ch in enumerate(self.abc_source):
            if ch.isspace():
                continue
            slot = (ord(ch) + idx) % dims
            vec[slot] += 1.0
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return self.apply_gamma(vec)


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
        """Vorzeichenerhaltende Gamma-Skalierung der 3D-DOM-Koordinaten."""
        return np.sign(self.coords) * (np.abs(self.coords) ** self.gamma)

    def compute_dom3d_hash(
        self,
        package_name: str,
        version: str,
        utc_iso: str,
        cycle_weights: Optional[Union[List[float], np.ndarray]] = None,
    ) -> str:
        scaled = self.gamma_scaled_coords()
        weights = (
            np.asarray(cycle_weights, dtype=np.float64)
            if cycle_weights is not None
            else np.ones(3, dtype=np.float64)
        )
        spec = np.concatenate([scaled, weights])
        self.spectral_vector = spec

        payload = {
            "name": package_name,
            "version": version,
            "utc": utc_iso,
            "marker": self.marker,
            "gamma": float(self.gamma),
            "coords_raw": np.round(self.coords, 8).tolist(),
            "coords_gamma": np.round(scaled, 8).tolist(),
            "spectral_vector": np.round(spec, 8).tolist(),
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.dom_hash = hashlib.sha256(raw).hexdigest()
        return self.dom_hash

    def to_dict(self) -> Dict[str, Any]:
        return {
            "coords": self.coords.tolist(),
            "coords_gamma": self.gamma_scaled_coords().tolist(),
            "gamma": float(self.gamma),
            "marker": self.marker,
            "dom_hash": self.dom_hash,
            "spectral_vector": self.spectral_vector.tolist() if self.spectral_vector is not None else None,
        }


def cosine_similarity_np(a: np.ndarray, b: np.ndarray) -> float:
    va = np.asarray(a, dtype=np.float64).ravel()
    vb = np.asarray(b, dtype=np.float64).ravel()
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.clip(np.dot(va, vb) / denom, -1.0, 1.0))


class SourceType(str, Enum):
    DEB = "deb"
    RPM = "rpm"
    PACMAN = "pacman"
    PYPI = "pypi"
    GITHUB = "github"
    GIT = "git"
    HTTP = "http"
    LOCAL = "local"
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
        if not self.version or not isinstance(self.version, str):
            raise ValueError("Version must be a non-empty string.")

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

        if self.dom_3d is not None and not isinstance(self.dom_3d, GammaDOM3D):
            raise TypeError("dom_3d must be a GammaDOM3D instance.")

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
            usable = min(dims, base.size)
            vec[:usable] = base[:usable]
            return self.apply_gamma(vec)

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
                "marker": self.marker,
                "gamma": float(self.gamma),
                "timestamp": self.timestamp.isoformat(),
                "dom_3d": self.dom_3d.to_dict() if self.dom_3d else None,
                "metadata": dict(self.metadata),
            }
            
    def pkg_to_ipynb(pkg: BasePackage, extra_cells: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    manifest = pkg.to_manifest(dims=8)
    cells: List[Dict[str, Any]] = [
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": [
                f"# APEXS Package: `{pkg.name}` v{pkg.version}\n",
                f"- Source: `{pkg.source.value if isinstance(pkg.source, Enum) else pkg.source}`\n",
                f"- Build system: `{pkg.build_system.value if isinstance(pkg.build_system, Enum) else (pkg.build_system or 'none')}`\n",
                f"- Hash: `{manifest['hash']}`\n",
            ],
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {"tags": ["apexs-manifest"]},
            "outputs": [],
            "source": [
                "import json\n",
                f"PKG_MANIFEST = json.loads({json.dumps(json.dumps(manifest, ensure_ascii=False))})\n",
                "PKG_MANIFEST['name'], PKG_MANIFEST['version']\n",
            ],
        },
    ]
    if extra_cells:
        cells.extend(extra_cells)

    return {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"name": "python3", "display_name": "Python 3"},
            "apexs": {
                "schema": "apexs.pkg.v1",
                "hash": manifest["hash"],
                "marker": pkg.marker,
                "gamma": float(pkg.gamma),
                "dom_3d": pkg.dom_3d.to_dict() if pkg.dom_3d else None,
            },
        },
        "cells": cells,
    }
    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    def to_csv_dict(self, meta_prefix: str = "meta_") -> Dict[str, Any]:
        base = self.to_dict()
        meta = base.pop("metadata", {})
        dom = base.pop("dom_3d", None) or {}
        row: Dict[str, Any] = {
            "name": base["name"],
            "version": base["version"],
            "source": base["source"],
            "build_system": base["build_system"] or "",
            "filepath": base["filepath"] or "",
            "sha256": base["sha256"] or "",
            "dom_hash": dom.get("dom_hash", ""),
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


if __name__ == "__main__":
    motif = ABCNotationEntity(
        name="motif_c_major",
        gamma=1.25,
        abc_source="X:1\nK:C\nC2 E2 G2 c2 |\n",
    )
    print(json.dumps(motif.to_manifest(dims=6), indent=2, ensure_ascii=False))
