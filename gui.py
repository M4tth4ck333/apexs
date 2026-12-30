from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from enum import Enum
import importlib.util
import inspect
from pathlib import Path
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from apexs.exporter import PackageExporter
from apexs.models import BasePackage, BuildSystem, SourceType


def _resolve_sha256(pkg: BasePackage) -> str | None:
    calc = getattr(pkg, "calculate_sha256", None)
    if calc is None:
        return None
    result = calc(force=True)
    if inspect.isawaitable(result):
        return asyncio.run(result)
    return result


def _enum_values(enum_cls: type[Enum]) -> list[str]:
    return [member.value for member in enum_cls]


def _ipython_available() -> bool:
    return importlib.util.find_spec("IPython") is not None


class PackageGUI:
    def __init__(self, master: tk.Tk):
        self.master = master
        self.master.title("APEXS Package Manager 2.0")

        self.packages: list[BasePackage] = []
        self.filepath: Path | None = None
        self.temp_metadata: dict[str, str] = {}

        source_values = _enum_values(SourceType)
        build_values = [""] + _enum_values(BuildSystem)

        self.name_var = tk.StringVar()
        self.version_var = tk.StringVar()
        self.source_var = tk.StringVar(value=source_values[0] if source_values else "")
        self.build_system_var = tk.StringVar(value="")
        self.gamma_var = tk.StringVar(value="1.0")
        self.file_label_var = tk.StringVar(value="Keine Datei gewählt")

        self._source_values = source_values
        self._build_values = build_values

        self._build_gui()

    def _build_gui(self) -> None:
        tk.Label(self.master, text="Name").grid(row=0, column=0, sticky="e", padx=6, pady=3)
        tk.Entry(self.master, textvariable=self.name_var, width=32).grid(
            row=0, column=1, padx=6, pady=3
        )

        tk.Label(self.master, text="Version").grid(row=1, column=0, sticky="e", padx=6, pady=3)
        tk.Entry(self.master, textvariable=self.version_var, width=32).grid(
            row=1, column=1, padx=6, pady=3
        )

        tk.Label(self.master, text="Source").grid(row=2, column=0, sticky="e", padx=6, pady=3)
        ttk.Combobox(
            self.master,
            textvariable=self.source_var,
            values=self._source_values,
            state="readonly",
            width=29,
        ).grid(row=2, column=1, padx=6, pady=3)

        tk.Label(self.master, text="Build-System").grid(
            row=3, column=0, sticky="e", padx=6, pady=3
        )
        ttk.Combobox(
            self.master,
            textvariable=self.build_system_var,
            values=self._build_values,
            state="readonly",
            width=29,
        ).grid(row=3, column=1, padx=6, pady=3)

        tk.Label(self.master, text="Gamma").grid(row=4, column=0, sticky="e", padx=6, pady=3)
        tk.Entry(self.master, textvariable=self.gamma_var, width=32).grid(
            row=4, column=1, padx=6, pady=3
        )

        base_row = 5
        tk.Label(self.master, textvariable=self.file_label_var, fg="gray30").grid(
            row=base_row, column=0, columnspan=2, pady=(4, 2)
        )

        ipython_ready = _ipython_available()
        buttons = [
            ("Datei wählen", self.choose_file, True),
            ("Metadatum hinzufügen", self.add_metadata, True),
            ("Paket hinzufügen", self.add_package, True),
            ("Pakete anzeigen", self.show_packages, True),
            ("Pakete exportieren (JSON)", self.export_json, True),
            ("Pakete exportieren (CSV)", self.export_csv, True),
            (
                "IPython-Konsole öffnen" if ipython_ready else "IPython nicht installiert",
                self.open_ipython_console,
                True,
            ),
        ]

        for offset, (text, cmd, enabled) in enumerate(buttons, start=1):
            state = tk.NORMAL if enabled else tk.DISABLED
            tk.Button(self.master, text=text, command=cmd, state=state, width=28).grid(
                row=base_row + offset, column=0, columnspan=2, pady=2
            )

    def open_ipython_console(self) -> None:
        if not _ipython_available():
            messagebox.showinfo(
                "IPython nicht verfügbar",
                "Das optionale Paket 'ipython' ist nicht installiert.\n"
                "Installation: pip install -e '.[ipython]'\n\n"
                "Fallback: Nutze die Standard-Python-Shell im Terminal mit "
                "'from apexs.models import BasePackage'.",
            )
            return

        snippet = (
            "import IPython; "
            "gui = globals().get('gui'); "
            "ns = {'gui': gui, 'packages': getattr(gui, 'packages', [])}; "
            "IPython.start_ipython(argv=[], user_ns=ns)"
        )
        cmd = [sys.executable, "-c", snippet]

        terminal_candidates = [
            (["x-terminal-emulator", "-e"], True),
            (["gnome-terminal", "--"], True),
            (["konsole", "-e"], True),
            (["xterm", "-e"], True),
        ]

        for term_args, _ in terminal_candidates:
            if shutil.which(term_args[0]):
                try:
                    subprocess.Popen([*term_args, *cmd])
                    return
                except OSError:
                    continue

        messagebox.showwarning(
            "Kein Terminal gefunden",
            "IPython ist installiert, aber es wurde kein externes Terminal gefunden.\n"
            "Starte stattdessen im Terminal:\n"
            f"{sys.executable} -m IPython",
        )

    def choose_file(self) -> None:
        path = filedialog.askopenfilename()
        if path:
            self.filepath = Path(path)
            self.file_label_var.set(f"Datei: {self.filepath.name}")

    def add_metadata(self) -> None:
        key = simpledialog.askstring("Metadatum", "Metadaten-Schlüssel:")
        if not key:
            return
        key = key.strip()
        value = simpledialog.askstring("Metadatum", f"Wert für '{key}':")
        if value is None:
            return
        clean_value = value.strip()
        self.temp_metadata[key] = clean_value
        messagebox.showinfo("Metadatum", f"Metadatum '{key}: {clean_value}' gespeichert.")

    def _parse_gamma(self) -> float:
        raw = self.gamma_var.get().strip().replace(",", ".")
        try:
            gamma = float(raw)
        except ValueError as exc:
            raise ValueError("Gamma muss eine gültige Zahl sein.") from exc
        if gamma <= 0:
            raise ValueError("Gamma muss größer als 0 sein.")
        return gamma

    def _reset_form(self) -> None:
        self.name_var.set("")
        self.version_var.set("")
        self.source_var.set(self._source_values[0] if self._source_values else "")
        self.build_system_var.set("")
        self.gamma_var.set("1.0")
        self.filepath = None
        self.file_label_var.set("Keine Datei gewählt")
        self.temp_metadata = {}

    def add_package(self) -> None:
        name = self.name_var.get().strip()
        version = self.version_var.get().strip()
        source = self.source_var.get().strip()
        build_system = self.build_system_var.get().strip() or None

        if not name or not version or not source:
            messagebox.showerror("Fehler", "Bitte Name, Version und Source angeben!")
            return

        try:
            gamma = self._parse_gamma()
            pkg = BasePackage(
                name=name,
                version=version,
                source=source,
                filepath=self.filepath,
                build_system=build_system,
                gamma=gamma,
                timestamp=datetime.now(timezone.utc),
            )
        except Exception as exc:
            messagebox.showerror("Fehler", f"Ungültige Paketdaten:\n{exc}")
            return

        for k, v in self.temp_metadata.items():
            pkg.set_metadata(k, v)

        if pkg.filepath and pkg.filepath.is_file():
            try:
                digest = _resolve_sha256(pkg)
                info = f"SHA256: {digest}" if digest else "Kein SHA256 ermittelt."
            except Exception as exc:
                info = f"Hash-Fehler: {exc}"
        else:
            info = "Keine Datei gewählt oder Datei existiert nicht."

        self.packages.append(pkg)
        self._reset_form()
        messagebox.showinfo("Erfolg", f"Paket '{name}' gespeichert (gamma={gamma}).\n{info}")

    def show_packages(self) -> None:
        if not self.packages:
            messagebox.showinfo("Pakete", "Keine Pakete vorhanden.")
            return

        lines = []
        for p in self.packages:
            src = p.source.value if isinstance(p.source, Enum) else p.source
            bs = (
                p.build_system.value
                if isinstance(p.build_system, Enum)
                else (p.build_system or "-")
            )
            gamma = getattr(p, "gamma", 1.0)
            lines.append(
                f"{p.name} {p.version} | {src} | {bs} | γ={gamma} | {p.timestamp.strftime('%Y-%m-%d')}"
            )
        messagebox.showinfo("Pakete", "\n".join(lines))

    def export_json(self) -> None:
        if not self.packages:
            messagebox.showerror("Fehler", "Keine Pakete zum Exportieren!")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("JSON Dateien", "*.json")]
        )
        if path:
            try:
                PackageExporter.to_json(self.packages, Path(path))
                messagebox.showinfo("Export", f"Pakete als JSON gespeichert: {path}")
            except Exception as exc:
                messagebox.showerror("Export-Fehler", str(exc))

    def export_csv(self) -> None:
        if not self.packages:
            messagebox.showerror("Fehler", "Keine Pakete zum Exportieren!")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV Dateien", "*.csv")]
        )
        if path:
            try:
                PackageExporter.to_csv(self.packages, Path(path))
                messagebox.showinfo("Export", f"Pakete als CSV gespeichert: {path}")
            except Exception as exc:
                messagebox.showerror("Export-Fehler", str(exc))


def main() -> None:
    root = tk.Tk()
    PackageGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
