# nibeopt — native HA integration.
# `make check` is the gate: the core has no Home Assistant in it, so the whole
# decision path is tested in a plain interpreter.

PYTHON ?= uv run --project . python

.PHONY: check test lint

check: test

test:
	$(PYTHON) -m pytest tests/ -q

lint:
	$(PYTHON) -c "import ast; [ast.parse(open(f).read()) for f in __import__('pathlib').Path('custom_components/nibeopt').glob('*.py')]; print('All integration files parse.')"
