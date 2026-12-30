#!/usr/bin/env pyodide2
from __future__ import annotations

import asyncio
import csv
import curses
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
            test_c.write_text(
                '#include <stdio.h>\nint main(void){printf("ok\\n");return 0;}\n',
                encoding="utf-8",
            )
            out, err = await self._run_cmd(
                tcc_bin, str(test_c), "-o", str(test_out), cwd=self.filepath
            )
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
        await self._run_cmd(
            sys.executable, "-m", "pip", "install", "--no-build-isolation", str(self.filepath)
        )
        exe = shutil.which(self.name)
        if exe:
            self.set_metadata("installed_executable", exe)

    def __repr__(self) -> str:
        src = self.source.value if isinstance(self.source, Enum) else self.source
        return f"<BasePackage {self.name} v{self.version} ({src})>"


class PackageTUI:
    def __init__(self, packages: list[BasePackage] | None = None) -> None:
        self.packages: list[BasePackage] = packages if packages is not None else []
        self.selected: int = 0
        self.filter_text: str = ""
        self.status: str = (
            "[a] Neu  [m] Meta  [f] Filter  [h] SHA256  [b] Build  [e] JSON  [c] CSV  [d] Details  [q] Quit"
        )

    def run(self) -> None:
        curses.wrapper(self._loop)

    def _filtered_packages(self) -> list[BasePackage]:
        needle = self.filter_text.strip().lower()
        if not needle:
            return self.packages
        return [
            p
            for p in self.packages
            if needle in p.name.lower()
            or needle in p.version.lower()
            or needle in p.source.value.lower()
            or (p.build_system and needle in p.build_system.value.lower())
        ]

    def _safe_addstr(
        self, win: Any, y: int, x: int, text: str, attr: int = curses.A_NORMAL
    ) -> None:
        h, w = win.getmaxyx()
        if y < 0 or y >= h or x < 0 or x >= w:
            return
        try:
            win.addstr(y, x, text[: max(0, w - x - 1)], attr)
        except curses.error:
            pass

    def _prompt(self, stdscr: Any, prompt_text: str) -> str:
        curses.echo()
        curses.curs_set(1)
        h, w = stdscr.getmaxyx()
        win_y = max(0, h - 1)
        stdscr.move(win_y, 0)
        stdscr.clrtoeol()
        self._safe_addstr(stdscr, win_y, 1, prompt_text)
        stdscr.refresh()
        raw = stdscr.getstr(win_y, min(len(prompt_text) + 2, max(1, w - 2)), 200)
        curses.noecho()
        curses.curs_set(0)
        return raw.decode("utf-8", errors="replace").strip()

    def _current_package(self) -> BasePackage | None:
        view = self._filtered_packages()
        if not view:
            self.status = "Kein passendes Paket ausgewählt."
            return None
        self.selected = max(0, min(self.selected, len(view) - 1))
        return view[self.selected]

    def _loop(self, stdscr: Any) -> None:
        curses.curs_set(0)
        stdscr.keypad(True)

        while True:
            stdscr.erase()
            height, width = stdscr.getmaxyx()
            view = self._filtered_packages()

            filter_info = f" | Filter: '{self.filter_text}'" if self.filter_text else ""
            title = f" APEXS Package TUI ({len(view)}/{len(self.packages)}){filter_info} "
            self._safe_addstr(stdscr, 0, 0, title.ljust(max(1, width - 1)), curses.A_REVERSE)
            self._safe_addstr(stdscr, 1, 0, "-" * max(1, width - 1))

            list_top = 2
            list_bottom = max(list_top + 1, height - 3)
            visible_rows = list_bottom - list_top

            if not view:
                msg = (
                    "Kein Paket mit aktuellem Filter. [f] Filter ändern/löschen."
                    if self.filter_text
                    else "Keine Pakete vorhanden. [a] Neues Paket anlegen."
                )
                self._safe_addstr(stdscr, list_top, 2, msg)
            else:
                self.selected = max(0, min(self.selected, len(view) - 1))
                start_idx = (
                    max(0, self.selected - visible_rows + 1)
                    if self.selected >= visible_rows
                    else 0
                )
                for offset in range(visible_rows):
                    idx = start_idx + offset
                    if idx >= len(view):
                        break
                    pkg = view[idx]
                    bs = pkg.build_system.value if pkg.build_system else "-"
                    sha = (pkg.sha256[:12] + "…") if pkg.sha256 else "no-sha256"
                    line = (
                        f"{pkg.name} v{pkg.version} | {pkg.source.value} | "
                        f"build={bs} | {sha}"
                    )
                    attr = curses.A_REVERSE if idx == self.selected else curses.A_NORMAL
                    self._safe_addstr(
                        stdscr, list_top + offset, 1, line.ljust(max(1, width - 2)), attr
                    )

            if height >= 3:
                self._safe_addstr(stdscr, height - 2, 0, "-" * max(1, width - 1))
                self._safe_addstr(stdscr, height - 1, 1, self.status[: max(1, width - 2)])

            stdscr.refresh()
            key = stdscr.getch()

            if key in (ord("q"), ord("Q")):
                break
            elif key in (curses.KEY_UP, ord("k")) and view:
                self.selected = (self.selected - 1) % len(view)
            elif key in (curses.KEY_DOWN, ord("j")) and view:
                self.selected = (self.selected + 1) % len(view)
            elif key in (ord("a"), ord("A")):
                self._action_add_package(stdscr)
            elif key in (ord("m"), ord("M")):
                self._action_set_metadata(stdscr)
            elif key in (ord("f"), ord("F")):
                self.filter_text = self._prompt(stdscr, "Filter (leer = alle):")
                self.selected = 0
                self.status = (
                    f"Filter gesetzt: '{self.filter_text}'"
                    if self.filter_text
                    else "Filter zurückgesetzt."
                )
            elif key in (ord("h"), ord("H")):
                self._action_hash_selected()
            elif key in (ord("b"), ord("B")):
                self._action_build_selected()
            elif key in (ord("e"), ord("E")):
                self._action_export_json(stdscr)
            elif key in (ord("c"), ord("C")):
                self._action_export_csv(stdscr)
            elif key in (ord("d"), ord("D"), 10, 13, curses.KEY_ENTER):
                self._action_show_details(stdscr)

    def _action_add_package(self, stdscr: Any) -> None:
        name = self._prompt(stdscr, "Paketname:")
        version = self._prompt(stdscr, "Version:")
        source = self._prompt(stdscr, "Source (deb/rpm/pacman/pypi/github/local/git/http):")
        build_raw = self._prompt(
            stdscr, "Build-System (optional, z.B. cmake/make/tcc_build/pip):"
        )
        path_raw = self._prompt(stdscr, "Pfad (optional):")
        if not name or not version or not source:
            self.status = "Abgebrochen: Name, Version und Source sind Pflicht."
            return
        try:
            pkg = BasePackage(
                name=name,
                version=version,
                source=source,
                filepath=Path(path_raw) if path_raw else None,
                build_system=build_raw or None,
                timestamp=datetime.now(timezone.utc),
            )
            self.packages.append(pkg)
            self.selected = max(0, len(self._filtered_packages()) - 1)
            self.status = f"Paket '{pkg.name}' angelegt."
        except Exception as exc:
            self.status = f"Fehler: {exc}"

    def _action_set_metadata(self, stdscr: Any) -> None:
        pkg = self._current_package()
        if not pkg:
            return
        key = self._prompt(stdscr, "Meta-Key (z.B. repo_url, github_user, clone_path):")
        if not key:
            self.status = "Metadaten-Eingabe abgebrochen."
            return
        val = self._prompt(stdscr, f"Wert für '{key}':")
        try:
            pkg.set_metadata(key, val)
            self.status = f"Meta '{key}' für '{pkg.name}' gesetzt."
        except Exception as exc:
            self.status = f"Meta-Fehler: {exc}"

    def _action_hash_selected(self) -> None:
        pkg = self._current_package()
        if not pkg:
            return
        try:
            digest = asyncio.run(pkg.calculate_sha256(force=True))
            self.status = (
                f"SHA256: {digest[:16]}…"
                if digest
                else f"Keine gültige Datei für '{pkg.name}'."
            )
        except Exception as exc:
            self.status = f"SHA256-Fehler: {exc}"

    def _action_build_selected(self) -> None:
        pkg = self._current_package()
        if not pkg:
            return
        try:
            asyncio.run(pkg.build())
            self.status = f"Build für '{pkg.name}' erfolgreich."
        except Exception as exc:
            self.status = f"Build-Fehler: {exc}"

    def _action_export_json(self, stdscr: Any) -> None:
        if not self.packages:
            self.status = "Keine Pakete zum Exportieren."
            return
        target = self._prompt(stdscr, "JSON-Datei [packages.json]:") or "packages.json"
        try:
            BasePackage.export_to_json(self.packages, Path(target))
            self.status = f"JSON exportiert: {target}"
        except Exception as exc:
            self.status = f"Export-Fehler: {exc}"

    def _action_export_csv(self, stdscr: Any) -> None:
        if not self.packages:
            self.status = "Keine Pakete zum Exportieren."
            return
        target = self._prompt(stdscr, "CSV-Datei [packages.csv]:") or "packages.csv"
        try:
            BasePackage.export_to_csv(self.packages, Path(target))
            self.status = f"CSV exportiert: {target}"
        except Exception as exc:
            self.status = f"Export-Fehler: {exc}"

    def _action_show_details(self, stdscr: Any) -> None:
        pkg = self._current_package()
        if not pkg:
            return
        stdscr.erase()
        h, w = stdscr.getmaxyx()
        self._safe_addstr(
            stdscr, 0, 0, f" {pkg.name} v{pkg.version} ".ljust(max(1, w - 1)), curses.A_REVERSE
        )
        for idx, line in enumerate(pkg.to_json().splitlines()[: max(1, h - 3)], start=1):
            self._safe_addstr(stdscr, idx, 1, line[: max(1, w - 2)])
        self._safe_addstr(stdscr, max(1, h - 1), 1, "Taste drücken zum Zurückkehren...")
        stdscr.refresh()
        stdscr.getch()


if __name__ == "__main__":
    PackageTUI().run()
