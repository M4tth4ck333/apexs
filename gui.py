from datetime import datetime, timezone
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

from base_package import BasePackage

try:
    from IPython.terminal.embed import InteractiveShellEmbed

    HAS_IPYTHON = True
except ImportError:
    InteractiveShellEmbed = None
    HAS_IPYTHON = False


class PackageGUI:
    def __init__(self, master: tk.Tk):
        self.master = master
        self.master.title("Alien Package Manager 2.0")

        self.packages: list[BasePackage] = []
        self.filepath: Path | None = None
        self.temp_metadata: dict[str, str] = {}
        self._ipython_thread: threading.Thread | None = None

        self.name_var = tk.StringVar()
        self.version_var = tk.StringVar()
        self.source_var = tk.StringVar()
        self.build_system_var = tk.StringVar()
        self.file_label_var = tk.StringVar(value="Keine Datei gewählt")

        self._build_gui()
        self.master.protocol("WM_DELETE_WINDOW", self._on_close)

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
            ("IPython-Shell öffnen", self.open_ipython_shell),
        ]

        for offset, (text, cmd) in enumerate(buttons, start=1):
            tk.Button(self.master, text=text, command=cmd, width=28).grid(
                row=base_row + offset, column=0, columnspan=2, pady=2
            )

    def open_ipython_shell(self) -> None:
        if not HAS_IPYTHON or InteractiveShellEmbed is None:
            messagebox.showwarning(
                "IPython fehlt",
                "Das Paket 'ipython' ist nicht installiert. Installiere es mit: pip install ipython",
            )
            return

        if self._ipython_thread and self._ipython_thread.is_alive():
            messagebox.showinfo("IPython", "Die IPython-Shell läuft bereits im Terminal.")
            return

        ns = {
            "gui": self,
            "master": self.master,
            "packages": self.packages,
            "BasePackage": BasePackage,
        }

        def _run_shell() -> None:
            shell = InteractiveShellEmbed(
                banner1=(
                    "\n=== APEXS IPython Shell ===\n"
                    "Verfügbar: gui, master, packages, BasePackage\n"
                ),
                exit_msg="IPython-Shell beendet.",
            )
            shell(local_ns=ns)

        self._ipython_thread = threading.Thread(target=_run_shell, daemon=True)
        self._ipython_thread.start()

    def _on_close(self) -> None:
        self.master.destroy()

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

        pkg = BasePackage(
            name=name,
            version=version,
            source=source,
            filepath=self.filepath,
            build_system=build_system,
            timestamp=datetime.now(timezone.utc),
        )

        for k, v in self.temp_metadata.items():
            pkg.set_metadata(k, v)

        if pkg.filepath and pkg.filepath.is_file():
            pkg.calculate_all_hashes()
            info = f"SHA256: {pkg.sha256}\nSHA1: {pkg.sha1}\nMD5: {pkg.md5}"
        else:
            info = "Keine Datei gewählt oder Datei existiert nicht."

        self.packages.append(pkg)
        self._reset_form()

        messagebox.showinfo("Erfolg", f"Paket '{name}' gespeichert.\n{info}")

    def show_packages(self) -> None:
        if not self.packages:
            messagebox.showinfo("Pakete", "Keine Pakete vorhanden.")
            return

        lines = [
            f"{p.name} {p.version} | {p.source} | {p.build_system or '-'} | {p.timestamp.strftime('%Y-%m-%d')}"
            for p in self.packages
        ]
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
