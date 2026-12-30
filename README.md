👽
# APEX Alienbased-pack_and_compile_mgrX (`apexs`) 👽

**Modularer Paketmanager & Mutationsmaschine**

Ursprünglich als Tool-Konverter-Skript entwickelt, bietet dieses Projekt maximale Flexibilität für Paketverwaltung, Format-Transmutationen und Build-Prozesse.

## Übersicht

**JanServer** (*Joint Areal Network*) dient als modularer Hub für Paket-Builds und -Management. Er kombiniert zentrale Datenhaltung, flexible Build-Engines und moderne Interfaces – versioniert, reproduzierbar und automatisiert.

## Architektur & Konzept

- **Zentrale ORM-Datenbank (SQLite3):** Paket-Metadaten, Build-Status, SHA-256-Hashes, Abhängigkeiten und Versionshistorie (über das optionale `db`-Extra mit SQLAlchemy).
- **Templates als Datenbankobjekte:** Versionierte Vorlagen für `pyproject.toml` / `setup.py`, `PKGBUILD`, RPM-Spec, `Dockerfile` oder `venv`-Konfigurationen.
- **Service-Backend (`JanServer`):** Nimmt Build-Aufträge entgegen, rendert Templates (z. B. mit Jinja2), orchestriert Subprozess-/Build-Läufe und bündelt Logs sowie Status über eine API.
- **DOM- & Extension-Brücke:** Optionaler MV3-Chromium-Side-Panel-Viewer mit lokalem NLP-Ranking und Manifest-Export in Richtung `JanServer`.
- **GitHub als Single Source of Truth:** Templates, Skripte, Quellcodes und Metadaten bleiben im Repository (`https://github.com/M4tth4ck333/apexs`) versioniert.

## Modulare Build-Engines

- **gcc & tinycc (`tcc`):** Für native C/C++-Pakete und schnelle Test-/Bootstrap-Builds.
- **Python:** Interpreter für PyPI-/Editable-Installationen und virtuelle Umgebungen.
- **alien, rpmbuild & makepkg:** Format-Konvertierung (`.deb` ↔ `.rpm` / Archive) und native Paket-Builds.
- **Docker:** Isolierte, containerisierte Build-Umgebungen.

## Features 🚀

- Paketkonvertierung und -erfassung zwischen `.deb`, `.rpm`, `.src`, Git/GitHub und weiteren Quellen
- Automatisierte Einrichtung von Python-Setups und virtuellen Umgebungen (`Makefile` + `pyproject.toml`)
- SQLite-fähige Paketdatenbank und JSON-/CSV-Exporte mit SHA-256-Verifikation
- Modular erweiterbar (z. B. für Netzwerk-/OSINT-Workflows oder 3D-DOM-Inspektion)
- Bedienbar als CLI (`apexs`), TUI (`apexs-tui`), Tkinter-GUI (`apexs-gui`) oder Webservice
- Containerisierbar via Docker und optional hinter Reverse-Proxy/Apache hostbar

## Installation & Einstieg

```bash
# Kern + optionales IPython-Extra
pip install -e ".[ipython]"

# Mit DB-, ML- und Server-Extras sowie Tests
pip install -e ".[db,ml,server,dev,ipython]"

apexs --help
apexs-tui
apexs-gui
Deployment (Webservice & Apache) 🖥️
Der empfohlene Pfad für JanServer ist ein ASGI/WSGI-Service (fastapi/uvicorn bzw. flask) hinter einem Reverse-Proxy. Für klassische Apache-Setups:

mod_wsgi installieren und aktivieren.

apexs.wsgi als Python-Einstiegspunkt bereitstellen.

Apache-Site mit WSGIScriptAlias konfigurieren.

Paket-Repositories statisch über Apache ausliefern.

Optional: REST-Endpunkte für Build-Aufträge und DOM-Snapshots anbinden.

JanServer (Joint Areal Network) 😉
Service (z. B. FastAPI/Flask mit SQLite-DB) für Build-Aufträge, Template-Rendering (Jinja2) und Status-/Log-Aggregation.

API-gesteuert durch CLI, TUI, GUI, Chromium-Extension und Webservices.
