.DEFAULT_GOAL := help

.PHONY: help dev build test cover cover-html fmt lint type pre-commit audit

help:
	@echo "make dev"
	@echo "	prepare development environment"
	@echo "make build"
	@echo "	build application"
	@echo "make test"
	@echo "	run tests"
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

dev: check-uv
	uv sync --all-extras --dev
	uv run pre-commit install

build:
	uv build

test:
	uv run python -m unittest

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
