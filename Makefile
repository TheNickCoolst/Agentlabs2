PYTHON ?= python3
TEST_CMD ?= $(PYTHON) -m unittest discover -s tests
BENCHMARK_CMD ?= $(PYTHON) -m agentlab benchmark --repeats 1 --seed 20261218 --only T-S1 --candidates 1 --skip-scalability --out build/benchmark_smoke.json

.PHONY: test tests benchmark coverage doc-links changelog

test:
	$(TEST_CMD)
	$(BENCHMARK_CMD)

tests:
	$(TEST_CMD)

benchmark:
	$(PYTHON) -m agentlab benchmark --repeats 3 --seed 20261218 --out build/benchmark.json

coverage:
	$(PYTHON) scripts/coverage_html.py --out build/coverage_html

doc-links:
	$(PYTHON) scripts/check_doc_links.py

changelog:
	$(PYTHON) scripts/changelog.py --out build/CHANGELOG.md
