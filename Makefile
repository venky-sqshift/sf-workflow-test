.PHONY: install test test-all lint boundaries clean

install:
	pip install -e ".[dev]"
	playwright install chromium

test:
	pytest -m "not integration"

test-all:
	pytest

lint:
	ruff check src tests
	mypy src

boundaries:
	python scripts/check_import_boundaries.py

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache build dist *.egg-info
	find . -type d -name __pycache__ -exec rm -rf {} +
