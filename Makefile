.DEFAULT_GOAL := run

PYTHON ?= python3
VENV ?= .venv
VENV_PYTHON = $(VENV)/bin/python

.PHONY: run install test

# Keep packages out of macOS's system/Homebrew Python environment.
$(VENV_PYTHON):
	$(PYTHON) -m venv "$(VENV)"

$(VENV)/.requirements-installed: requirements.txt $(VENV_PYTHON)
	"$(VENV_PYTHON)" -m pip install -r requirements.txt
	touch "$@"

install: $(VENV)/.requirements-installed

run: install
	"$(VENV_PYTHON)" -m reset_ld

test: install
	"$(VENV_PYTHON)" -m pip install -r requirements-dev.txt
	"$(VENV_PYTHON)" -m pytest
