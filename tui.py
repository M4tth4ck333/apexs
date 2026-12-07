from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import logging
import shutil
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable

LOG_FILE = "package_manager.log"
DEFAULT_LOG_LEVEL = logging.INFO
DEFAULT_CMD_TIMEOUT = 120.0


class SourceType(str, Enum):
    DEB = "deb"
    RPM = "rpm"
    PACMAN = "pacman"
    PYPI = "pypi"
    GITHUB = "github"
    LOCAL = "local"
    GIT = "git"
    HTTP = "http"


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
    TCC_BUILD = "tcc_build"


@dataclass
class BasePackage:
    name: str
    version: str
    source: str | SourceType
    filepath: Path | None = None
    build_system: str | BuildSystem | None = None
    sha256: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._validate_fields()
        self._convert_enums()

    def _validate_fields(self) -> None:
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

    def _convert_enums(self) -> None:
        if isinstance(self.source, str):
            try:
                self.source = SourceType(self.source.lower())
            except ValueError as exc:
                allowed = [s.value for s in SourceType]
                raise ValueError(f"Invalid source type '{self.source}'. Allowed: {allowed}") from exc
        elif not isinstance(self.source, SourceType):
            raise TypeError("source must be a string or SourceType Enum.")

        if self.build_system is not None:
            if isinstance(self.build_system, str):
                try:
                    self.build_system = BuildSystem(self.build_system.lower())
                except ValueError as exc:
                    allowed = [b.value for b in BuildSystem]
                    raise ValueError(
                        f"Unsupported build system '{self.build_system}'. Allowed: {allowed}"
                    ) from exc
            elif not isinstance(self.build_system, BuildSystem):
                raise TypeError("build_system must be a string or BuildSystem Enum.")

    def set_metadata(self, key: str, value: Any) -> None:
        if not isinstance(key, str):
            raise TypeError("Metadata key must be a string.")
        self.metadata[key] = value

    def get_metadata(self, key: str, default: Any = None) -> Any:
        return self.metadata.get(key, default)

    async def calculate_sha256(self, force: bool = False) -> str | None:
        if self.sha256 is not None and not force:
            return self.sha256
        if not self.filepath or not self.filepath.is_file():
            logging.warning(
                "Cannot calculate SHA256 for '%s': filepath not set or not a single file.",
                self.name,
            )
            return None

        h = hashlib.sha256()
        try:
            with open(self.filepath, "rb") as f:
                while chunk := await asyncio.to_thread(f.read, 65536):
                    h.update(chunk)
            self.sha256 = h.hexdigest()
            return self.sha256
        except Exception as exc:
            logging.error("Error calculating SHA256 for '%s': %s", self.name, exc)
            return None

    def to_json_dict(self) -> dict[str, Any]:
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

    def to_csv_dict(self, meta_prefix: str = "meta_") -> dict[str, Any]:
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
        packages: list[BasePackage],
        filepath: Path,
        exporter_func: Callable[[list[BasePackage], Any], None],
        mode: str,
        **kwargs: Any,
    ) -> None:
        if not packages:
            logging.warning("No packages to export to %s.", filepath)
            return
        try:
            with open(filepath, mode, encoding="utf-8", **kwargs) as f:
                exporter_func(packages, f)
            logging.info("Packages successfully exported to %s.", filepath)
        except Exception as exc:
            logging.error("Failed to export packages to %s: %s", filepath, exc)
            raise RuntimeError(f"Export failed: {exc}") from exc

    @staticmethod
    def export_to_csv(packages: list[BasePackage], filepath: Path) -> None:
        def _write_csv(pkgs: list[BasePackage], f: Any) -> None:
            keys: set[str] = set()
            rows = [p.to_csv_dict() for p in pkgs]
            for row in rows:
                keys.update(row.keys())
            ordered_keys = [
                "name",
                "version",
                "source",
                "build_system",
                "filepath",
                "sha256",
                "timestamp",
            ]
            remaining_keys = sorted(k for k in keys if k not in ordered_keys)
            final_keys = ordered_keys + remaining_keys
            writer = csv.DictWriter(f, fieldnames=final_keys)
            writer.writeheader()
            writer.writerows(rows)

        BasePackage._export_to_file(packages, filepath, _write_csv, "w", newline="")

    @staticmethod
    def export_to_json(packages: list[BasePackage], filepath: Path) -> None:
        def _write_json(pkgs: list[BasePackage], f: Any) -> None:
            data = [p.to_json_dict() for p in pkgs]
            json.dump(data, f, indent=2, ensure_ascii=False)

        BasePackage._export_to_file(packages, filepath, _write_json, "w")

    async def _run_cmd(
        self,
        *args: str,
        cwd: Path | None = None,
        timeout: float = DEFAULT_CMD_TIMEOUT,
    ) -> tuple[str, str]:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(cwd) if cwd else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.communicate()
            raise RuntimeError(f"Command timed out ({timeout}s): {' '.join(args)}") from exc

        stdout = stdout_b.decode(errors="replace").strip()
        stderr = stderr_b.decode(errors="replace").strip()
        if proc.returncode != 0:
            raise RuntimeError(
                f"Command failed ({proc.returncode}): {' '.join(args)}\n{stderr or stdout}"
            )
        return stdout, stderr

    async def build(self) -> None:
        if not self.build_system:
            raise RuntimeError(f"Cannot build package '{self.name}': No build system defined.")

        if self.source in (SourceType.GITHUB, SourceType.GIT):
            if not self.filepath or not self.filepath.is_dir():
                await self._clone_repository()

        if self.build_system == BuildSystem.PIP:
            await self._build_pip_install()
        elif self.build_system == BuildSystem.TCC_BUILD:
            await self._build_tcc()
        elif self.build_system == BuildSystem.MAKE:
            await self._build_make()
        elif self.build_system == BuildSystem.CMAKE:
            await self._build_cmake()
        else:
            logging.info(
                "No specialized builder for '%s' (%s); skipping native build step.",
                self.name,
                self.build_system.value,
            )

    async def _clone_repository(self) -> None:
        repo_url = self.metadata.get("repo_url")
        if not repo_url and self.source == SourceType.GITHUB:
            gh_user = self.metadata.get("github_user")
            if not gh_user:
                raise ValueError(
                    f"Provide 'repo_url' or 'github_user' in metadata for '{self.name}'."
                )
            repo_url = f"https://github.com/{gh_user}/{self.name}.git"
        elif not repo_url:
            raise ValueError(f"Missing 'repo_url' in metadata for '{self.name}'.")

        clone_dir = Path(self.metadata.get("clone_path", Path.cwd() / self.name))
        if clone_dir.exists() and any(clone_dir.iterdir()):
            self.filepath = clone_dir
            return

        await self._run_cmd("git", "clone", repo_url, str(clone_dir))
        self.filepath = clone_dir

    async def _build_make(self) -> None:
        if not self.filepath or not self.filepath.is_dir():
            raise RuntimeError(f"Missing source directory for '{self.name}'.")
        out, _ = await self._run_cmd("make", "-C", str(self.filepath))
        if out:
            logging.debug("[make:%s] %s", self.name, out)

    async def _build_cmake(self) -> None:
        if not self.filepath or not self.filepath.is_dir():
            raise RuntimeError(f"Missing source directory for '{self.name}'.")
        build_dir = self.filepath / "build"
        build_dir.mkdir(parents=True, exist_ok=True)
        await self._run_cmd("cmake", str(self.filepath), "-B", str(build_dir))
        await self._run_cmd("cmake", "--build", str(build_dir))

    async def _build_tcc(self) -> None:
        if not self.filepath or not self.filepath.is_dir():
            raise RuntimeError(f"Missing source directory for '{self.name}'.")

        local_tcc = self.filepath / "tcc"
        tcc_bin = str(local_tcc) if local_tcc.is_file() else (shutil.which("tcc") or "")
        if not tcc_bin:
            raise RuntimeError(f"TCC binary not found for '{self.name}'.")

        test_c = self.filepath / "temp_test.c"
        test_out = self.filepath / "temp_test_output"
        try:
            test_c.write_text('#include <stdio.h>\nint main(void){printf("ok\\n");return 0;}\n', encoding="utf-8")
            out, err = await self._run_cmd(tcc_bin, str(test_c), "-o", str(test_out), cwd=self.filepath)
            if out:
                logging.info("[tcc:%s] %s", self.name, out)
            if err:
                logging.warning("[tcc:%s stderr] %s", self.name, err)
        finally:
            test_c.unlink(missing_ok=True)
            test_out.unlink(missing_ok=True)

    async def _build_pip_install(self) -> None:
        if not self.filepath or not self.filepath.is_dir():
            raise RuntimeError(f"Missing source directory for '{self.name}'.")
        await self._run_cmd(sys.executable, "-m", "pip", "install", "--no-build-isolation", str(self.filepath))
        exe = shutil.which(self.name)
        if exe:
            self.set_metadata("installed_executable", exe)

    def __repr__(self) -> str:
        src = self.source.value if isinstance(self.source, Enum) else self.source
        return f"<BasePackage {self.name} v{self.version} ({src})>"
