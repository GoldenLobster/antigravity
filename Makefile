.PHONY: test check-upstream build-local clean

PYTHON ?= python3

test:
	$(PYTHON) tests/run_tests.py

check-upstream:
	$(PYTHON) -m scripts.upstream.release_checker --state-file data/releases.json

build-local:
	$(PYTHON) -m scripts.install_local --output-dir dist

clean:
	rm -rf dist work build out .pytest_cache
