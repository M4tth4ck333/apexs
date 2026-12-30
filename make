SHELL := /bin/sh
PYTHON ?= python3
VENV ?= .venv
VENV_BIN := $(VENV)/bin
PY := $(VENV_BIN)/python
PIP := $(VENV_BIN)/pip
PYTEST := $(VENV_BIN)/pytest

.PHONY: help venv install install-dev test check-ipython clean

help:
	@echo "Targets:"
	@echo "  venv          - Erstellt die virtuelle Umgebung in $(VENV)"
	@echo "  install       - Editable Install von apexs (Kern + optionales ipython-Extra)"
	@echo "  install-dev   - Editable Install inkl. dev- und ipython-Extras"
	@echo "  test          - Fuehrt pytest aus"
	@echo "  check-ipython - Prueft optional, ob IPython im Venv verfuegbar ist"
	@echo "  clean         - Entfernt Build-/Cache-Artefakte (ohne $(VENV))"

venv:
	test -d "$(VENV)" || $(PYTHON) -m venv "$(VENV)"
	$(PIP) install --upgrade pip

install: venv
	$(PIP) install --no-build-isolation -e ".[ipython]"

install-dev: venv
	$(PIP) install --no-build-isolation -e ".[dev,ipython]"

test: install-dev
	$(PYTEST) -q

check-ipython: venv
	@if $(PY) -c "import IPython; print(IPython.__version__)" 2>/dev/null; then \
		echo "IPython OK"; \
	else \
		echo "IPython nicht installiert (optional: pip install -e '.[ipython]')"; \
	fi

clean:
	rm -rf build dist *.egg-info .pytest_cache __pycache__ apexs/__pycache__
