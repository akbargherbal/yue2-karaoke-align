PYTHON ?= python3

.PHONY: check docs test

# One command that works on a small box: no venv, no models, no network.
check: docs test

docs:
	$(PYTHON) scripts/check_docs.py

test:
	$(PYTHON) -m unittest discover -s tests
