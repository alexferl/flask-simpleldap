.DEFAULT_GOAL := help

.PHONY: help dev build test test-integration cover cover-html fmt lint type pre-commit audit check-uv check-docker

help:
	@echo "make dev"
	@echo "	prepare development environment"
	@echo "make build"
	@echo "	build application"
	@echo "make test"
	@echo "	run tests"
	@echo "make test-integration"
	@echo "	run integration tests against a real OpenLDAP server"
	@echo "make cover"
	@echo "	run tests and coverage"
	@echo "make cover-html"
	@echo "	run tests, coverage and open HTML report"
	@echo "make fmt"
	@echo "	run ruff linter and formatter"
	@echo "make lint"
	@echo "	run ruff linter and formatter checks"
	@echo "make type"
	@echo "	run mypy static type checker"
	@echo "make pre-commit"
	@echo "	run pre-commit hooks"
	@echo "make audit"
	@echo "	audit dependencies for vulnerabilities"

check-uv:
ifeq (, $(shell which uv))
	$(error "uv not in $(PATH), uv (https://docs.astral.sh/uv/) is required")
endif

check-docker:
ifeq (, $(shell which docker))
	$(error "docker not in $(PATH), Docker (https://docs.docker.com/) is required")
endif

dev: check-uv
	uv sync --all-extras --dev
	uv run pre-commit install

build:
	uv build

test:
	uv run python -m unittest

test-integration: check-docker check-uv
	@LDAP_TEST_ADMIN_PASSWORD=$$(openssl rand -hex 16); \
	export LDAP_TEST_ADMIN_PASSWORD; \
	docker compose up -d --wait; \
	rc=0; \
	LDAP_TEST_SERVER=1 uv run python -m unittest tests.test_integration -v || rc=$$?; \
	docker compose down -v; \
	exit $$rc

cover:
	uv run coverage run -m unittest
	uv run coverage report -m

cover-html:
	uv run coverage run -m unittest
	uv run coverage html
	open htmlcov/index.html

fmt:
	uv run ruff check --fix
	uv run ruff format

lint:
	uv run ruff check
	uv run ruff format --check

type:
	uv run mypy .

pre-commit:
	uv run pre-commit run --all-files

audit:
	uv lock --check
	uv audit
