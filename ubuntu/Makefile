VENV := .venv
PY := $(VENV)/bin/python
SLIPSTREAM := $(VENV)/bin/slipstream

.PHONY: setup setup-qt5 gui demo doctor bench sandbox test lint deb clean install-desktop

setup:
	uv venv --python 3.12 $(VENV)
	uv pip install --python $(PY) -e ".[gui,dev]"

setup-qt5:
	uv venv --python 3.12 --system-site-packages $(VENV)
	uv pip install --python $(PY) -e ".[dev]"

gui:
	$(SLIPSTREAM) gui

demo:
	$(SLIPSTREAM) demo

sandbox:
	$(SLIPSTREAM) sandbox

doctor:
	$(SLIPSTREAM) doctor

bench:
	$(SLIPSTREAM) bench --json

deb:
	bash scripts/build-deb.sh

test:
	$(VENV)/bin/pytest

lint:
	$(VENV)/bin/ruff check src tests

install-desktop:
	$(SLIPSTREAM) install-desktop

clean:
	rm -rf .pytest_cache .ruff_cache build dist src/*.egg-info
