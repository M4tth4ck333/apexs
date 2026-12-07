from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

from base_package import BasePackage


class PackageGUI:
    def __init__(self, master: tk.Tk):
        self.master = master
        self.master.title("Alien Package Manager 2.0")

        self.packages: list[BasePackage] = []
        self.filepath: Path | None = None
        self.temp_metadata: dict[str, str] = {}

        self.name_var = tk.StringVar()
        self.version_var = tk.StringVar()
        self.source_var = tk.StringVar()
        self.build_system_var = tk.StringVar()
        self.file_label_var = tk.StringVar(value="Keine Datei gewählt")

        self._build_gui()

    def _build_gui(self) -> None:
        fields = [
            ("Name", self.name_var),
            ("Version", self.version_var),
            ("Source", self.source_var),
            ("Build-System", self.build_system_var),
        ]

        for row, (label_text, var) in enumerate(fields):
            tk.Label(self.master, text=label_text).grid(
                row=row, column=0, sticky="e", padx=6, pady=3
            )
            tk.Entry(self.master, textvariable=var, width=32).grid(
                row=row, column=1, padx=6, pady=3
            )

        base_row = len(fields)

        tk.Label(
            self.master, textvariable=self.file_label_var, fg="gray30"
        ).grid(row=base_row, column=0, columnspan=2, pady=(4, 2))

        buttons = [
            ("Datei wählen", self.choose_file),
            ("Metadatum hinzufügen", self.add_metadata),
            ("Paket hinzufügen", self.add_package),
            ("Pakete anzeigen", self.show_packages),
            ("Pakete exportieren (JSON)", self.export_json),
            ("Pakete exportieren (CSV)", self.export_csv),
        ]

        for offset, (text, cmd) in enumerate(buttons, start=1):
            tk.Button(self.master, text=text, command=cmd, width=28).grid(
                row=base_row + offset, column=0, columnspan=2, pady=2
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
        self.temp_metadata[key] = value.strip()
        messagebox.showinfo("Metadatum", f"Metadatum '{key}: {value}' gespeichert.")

    def _reset_form(self) -> None:
        self.name_var.set("")
        self.version_var.set("")
        self.source_var.set("")
        self.build_system_var.set("")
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
            pkg = BasePackage(
                name=name,
                version=version,
                source=source,
                filepath=self.filepath,
                build_system=build_system,
                timestamp=datetime.now(timezone.utc),
            )
        except Exception as exc:
            messagebox.showerror("Fehler", f"Ungültige Paketdaten:\n{exc}")
            return

        for k, v in self.temp_metadata.items():
            pkg.set_metadata(k, v)

        if pkg.filepath and pkg.filepath.is_file():
            if hasattr(pkg, "calculate_all_hashes"):
                pkg.calculate_all_hashes()
                info = (
                    f"SHA256: {pkg.sha256}\n"
                    f"SHA1: {getattr(pkg, 'sha1', '-')}\n"
                    f"MD5: {getattr(pkg, 'md5', '-')}"
                )
            elif hasattr(pkg, "calculate_sha256"):
                sha256 = pkg.calculate_sha256()
                info = f"SHA256: {sha256}"
            else:
                info = "Keine Hash-Methode auf BasePackage gefunden."
        else:
            info = "Keine Datei gewählt oder Datei existiert nicht."

        self.packages.append(pkg)
        self._reset_form()

        messagebox.showinfo("Erfolg", f"Paket '{name}' gespeichert.\n{info}")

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
            lines.append(
                f"{p.name} {p.version} | {src} | {bs} | {p.timestamp.strftime('%Y-%m-%d')}"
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
            BasePackage.export_to_json(self.packages, Path(path))
            messagebox.showinfo("Export", f"Pakete als JSON gespeichert: {path}")

    def export_csv(self) -> None:
        if not self.packages:
            messagebox.showerror("Fehler", "Keine Pakete zum Exportieren!")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV Dateien", "*.csv")]
        )
        if path:
            BasePackage.export_to_csv(self.packages, Path(path))
            messagebox.showinfo("Export", f"Pakete als CSV gespeichert: {path}")


if __name__ == "__main__":
    root = tk.Tk()
    app = PackageGUI(root)
    root.mainloop()
